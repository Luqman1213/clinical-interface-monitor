"""Minimal DICOM Part 10 header reader/writer (Explicit VR Little Endian), no external dependencies.

Only the attributes needed for order/image reconciliation are read; pixel data is skipped.
"""
from __future__ import annotations

import struct
from pathlib import Path

TAGS = {
    (0x0008, 0x0020): "StudyDate",
    (0x0008, 0x0050): "AccessionNumber",
    (0x0008, 0x0060): "Modality",
    (0x0010, 0x0010): "PatientName",
    (0x0010, 0x0020): "PatientID",
    (0x0020, 0x000D): "StudyInstanceUID",
}
LONG_VR = {b"OB", b"OW", b"OF", b"SQ", b"UT", b"UN"}
EXPLICIT_LE = "1.2.840.10008.1.2.1"


class DicomError(ValueError):
    pass


def read_header(path: Path) -> dict[str, str]:
    data = Path(path).read_bytes()
    if len(data) < 132 or data[128:132] != b"DICM":
        raise DicomError(f"{Path(path).name}: not a DICOM Part 10 file")
    pos, out = 132, {}
    while pos + 8 <= len(data):
        group, elem = struct.unpack_from("<HH", data, pos)
        vr = data[pos + 4:pos + 6]
        if vr in LONG_VR:
            length = struct.unpack_from("<I", data, pos + 8)[0]
            pos += 12
        else:
            length = struct.unpack_from("<H", data, pos + 6)[0]
            pos += 8
        if group == 0x7FE0:                    # pixel data: stop
            break
        if (group, elem) in TAGS:
            out[TAGS[(group, elem)]] = data[pos:pos + length].decode("ascii", "replace").strip("\x00 ")
        pos += length
    return out


def _element(group: int, elem: int, vr: bytes, value: bytes) -> bytes:
    if len(value) % 2:
        value += b"\x00" if vr == b"UI" else b" "
    if vr in LONG_VR:
        return struct.pack("<HH2sHI", group, elem, vr, 0, len(value)) + value
    return struct.pack("<HH2sH", group, elem, vr, len(value)) + value


def write_minimal(path: Path, attrs: dict[str, str]) -> None:
    """Write a small DICOM file with the given attributes (for tests and sample data)."""
    vrs = {"StudyDate": b"DA", "AccessionNumber": b"SH", "Modality": b"CS", "PatientName": b"PN",
           "PatientID": b"LO", "StudyInstanceUID": b"UI"}
    meta_body = _element(0x0002, 0x0010, b"UI", EXPLICIT_LE.encode())
    meta = _element(0x0002, 0x0000, b"UL", struct.pack("<I", len(meta_body))) + meta_body
    body = b""
    for (g, e), name in sorted(TAGS.items()):
        if name in attrs:
            body += _element(g, e, vrs[name], attrs[name].encode("ascii"))
    Path(path).write_bytes(b"\x00" * 128 + b"DICM" + meta + body)
