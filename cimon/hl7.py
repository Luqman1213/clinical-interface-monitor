"""Minimal HL7 v2.x parser, validator and ACK builder (no external dependencies)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

# Required segments and fields per message type (simplified interface specification)
RULES: dict[str, dict] = {
    "ADT^A01": {"segments": ["MSH", "EVN", "PID", "PV1"], "fields": ["PID-3.1", "PID-5", "PV1-2"]},
    "ADT^A08": {"segments": ["MSH", "EVN", "PID"], "fields": ["PID-3.1", "PID-5"]},
    "ORM^O01": {"segments": ["MSH", "PID", "ORC", "OBR"], "fields": ["PID-3.1", "ORC-1", "OBR-4", "ORC-2"]},
    "ORU^R01": {"segments": ["MSH", "PID", "OBR", "OBX"], "fields": ["PID-3.1", "OBR-4", "OBX-3", "OBX-5"]},
}
DATE_FIELDS = {"PID-7", "EVN-2", "OBR-7"}


class HL7Error(ValueError):
    pass


@dataclass
class Message:
    raw: str
    segments: list[list[str]] = field(default_factory=list)
    comp_sep: str = "^"

    @classmethod
    def parse(cls, raw: str) -> Message:
        text = raw.strip().replace("\r\n", "\r").replace("\n", "\r")
        if not text.startswith("MSH"):
            raise HL7Error("message must start with MSH segment")
        field_sep = text[3]
        comp_sep = text[4]
        segments = [s.split(field_sep) for s in text.split("\r") if s.strip()]
        # MSH-1 is the field separator itself: insert it so that field numbers match the standard
        segments[0].insert(1, field_sep)
        return cls(raw=text, segments=segments, comp_sep=comp_sep)

    def segment(self, name: str) -> list[str] | None:
        return next((s for s in self.segments if s[0] == name), None)

    def get(self, path: str) -> str:
        """Value by path, e.g. 'PID-3' or 'PID-5.1' (component). Empty string if missing."""
        m = re.fullmatch(r"([A-Z0-9]{3})-(\d+)(?:\.(\d+))?", path)
        if not m:
            raise ValueError(f"invalid path {path}")
        seg = self.segment(m.group(1))
        idx = int(m.group(2))
        if seg is None or idx >= len(seg):
            return ""
        value = seg[idx]
        if m.group(3):
            comps = value.split(self.comp_sep)
            c = int(m.group(3)) - 1
            return comps[c] if c < len(comps) else ""
        return value

    @property
    def message_type(self) -> str:
        parts = self.get("MSH-9").split(self.comp_sep)
        return "^".join(parts[:2])

    @property
    def control_id(self) -> str:
        return self.get("MSH-10")

    @property
    def patient_id(self) -> str:
        return self.get("PID-3.1")


def validate(msg: Message) -> list[str]:
    """Return a list of problems; empty list = message accepted."""
    errors = []
    if not msg.control_id:
        errors.append("MSH-10 message control ID missing")
    rules = RULES.get(msg.message_type)
    if rules is None:
        return errors + [f"message type {msg.message_type or '(empty)'} not supported by this interface"]
    present = {s[0] for s in msg.segments}
    errors += [f"segment {s} missing" for s in rules["segments"] if s not in present]
    errors += [f"{f} is empty" for f in rules["fields"] if msg.segment(f[:3]) is not None and not msg.get(f)]
    for f in DATE_FIELDS:
        value = msg.get(f)
        if value and not _valid_ts(value):
            errors.append(f"{f} has invalid date/time '{value}'")
    return errors


def _valid_ts(value: str) -> bool:
    """HL7 DTM: YYYYMMDD[HHMM[SS]][+/-ZZZZ] with a real calendar date."""
    m = re.fullmatch(r"(\d{8})(\d{4}(\d{2})?)?([+-]\d{4})?", value)
    if not m:
        return False
    try:
        datetime.strptime(m.group(1) + (m.group(2) or "0000")[:4], "%Y%m%d%H%M")
    except ValueError:
        return False
    return True


def build_ack(msg: Message, errors: list[str], now: datetime | None = None) -> str:
    """ACK as the receiving system answers: AA accepted, AE error, AR rejected (unsupported type)."""
    now = now or datetime.now()
    if not errors:
        code = "AA"
    elif msg.message_type not in RULES:
        code = "AR"
    else:
        code = "AE"
    fs, cs = msg.get("MSH-1") or "|", msg.comp_sep
    msh = fs.join(["MSH", f"{cs}~\\&", msg.get("MSH-5"), msg.get("MSH-6"), msg.get("MSH-3"), msg.get("MSH-4"),
                   now.strftime("%Y%m%d%H%M%S"), "", f"ACK{cs}{msg.message_type.split('^')[-1]}",
                   f"ACK{msg.control_id}", msg.get("MSH-11") or "P", msg.get("MSH-12") or "2.5"])
    msa = fs.join(["MSA", code, msg.control_id, "; ".join(errors)[:200]])
    return "\r".join([msh, msa]) + "\r"


# MLLP framing used for HL7 over TCP
START, END = b"\x0b", b"\x1c\x0d"


def mllp_frame(text: str) -> bytes:
    return START + text.encode("utf-8") + END


def mllp_unframe(data: bytes) -> str:
    if not (data.startswith(START) and data.endswith(END)):
        raise HL7Error("invalid MLLP frame")
    return data[1:-2].decode("utf-8")
