"""Interface monitoring: process HL7 messages, log them in a database, reconcile orders with DICOM studies.

    python -m cimon.monitor samples --db monitor.sqlite
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from .dicom import DicomError, read_header
from .hl7 import HL7Error, Message, build_ack, validate

SCHEMA = """
CREATE TABLE IF NOT EXISTS message_log (
    control_id TEXT, message_type TEXT, patient_id TEXT, accession TEXT,
    status TEXT, ack_code TEXT, errors TEXT, file TEXT, received_at TEXT
);
CREATE TABLE IF NOT EXISTS dicom_study (
    study_uid TEXT, accession TEXT, patient_id TEXT, modality TEXT, study_date TEXT, file TEXT
);
"""


def connect(path: str = ":memory:") -> sqlite3.Connection:
    con = sqlite3.connect(path)
    con.executescript(SCHEMA)
    return con


def process_hl7(con: sqlite3.Connection, path: Path) -> str:
    raw = path.read_text(encoding="utf-8")
    try:
        msg = Message.parse(raw)
        errors = validate(msg)
    except HL7Error as exc:
        con.execute("INSERT INTO message_log VALUES (?,?,?,?,?,?,?,?,?)",
                    ("", "", "", "", "REJECTED", "AR", str(exc), path.name, datetime.now().isoformat()))
        return "AR"
    ack = build_ack(msg, errors)
    code = ack.split("\r")[1].split("|")[1]
    accession = msg.get("ORC-2") or msg.get("OBR-2")
    con.execute("INSERT INTO message_log VALUES (?,?,?,?,?,?,?,?,?)",
                (msg.control_id, msg.message_type, msg.patient_id, accession,
                 "OK" if code == "AA" else "ERROR", code, "; ".join(errors), path.name, datetime.now().isoformat()))
    return code


def process_dicom(con: sqlite3.Connection, path: Path) -> None:
    h = read_header(path)
    con.execute("INSERT INTO dicom_study VALUES (?,?,?,?,?,?)",
                (h.get("StudyInstanceUID", ""), h.get("AccessionNumber", ""), h.get("PatientID", ""),
                 h.get("Modality", ""), h.get("StudyDate", ""), path.name))


RECONCILE_SQL = """
-- order without images
SELECT 'ORDER_WITHOUT_IMAGES' AS issue, o.accession, o.patient_id, NULL AS dicom_patient_id
FROM message_log o
WHERE o.message_type = 'ORM^O01' AND o.status = 'OK'
  AND NOT EXISTS (SELECT 1 FROM dicom_study d WHERE d.accession = o.accession)
UNION ALL
-- images without order
SELECT 'IMAGES_WITHOUT_ORDER', d.accession, NULL, d.patient_id
FROM dicom_study d
WHERE NOT EXISTS (SELECT 1 FROM message_log o WHERE o.message_type = 'ORM^O01' AND o.accession = d.accession)
UNION ALL
-- same accession, different patient: patient safety issue
SELECT 'PATIENT_ID_MISMATCH', o.accession, o.patient_id, d.patient_id
FROM message_log o JOIN dicom_study d ON d.accession = o.accession
WHERE o.message_type = 'ORM^O01' AND o.patient_id <> d.patient_id
ORDER BY 1, 2
"""


def reconcile(con: sqlite3.Connection) -> list[tuple]:
    return con.execute(RECONCILE_SQL).fetchall()


def run(folder: Path, db: str = ":memory:") -> dict:
    con = connect(db)
    for f in sorted((folder / "hl7").glob("*.hl7")):
        process_hl7(con, f)
    for f in sorted((folder / "dicom").glob("*.dcm")):
        try:
            process_dicom(con, f)
        except DicomError as exc:
            print(f"WARN {exc}", file=sys.stderr)
    con.commit()
    log = con.execute(
        "SELECT file, message_type, control_id, ack_code, errors FROM message_log ORDER BY file").fetchall()
    return {"log": log, "issues": reconcile(con)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="HL7/DICOM interface monitor")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--db", default=":memory:")
    args = ap.parse_args(argv)
    res = run(args.folder, args.db)
    print("HL7 messages")
    for file, mtype, cid, code, err in res["log"]:
        print(f"  {code}  {file:<28} {mtype or '-':<9} {cid or '-':<10} {err}")
    print("\nOrder / image reconciliation")
    for issue, acc, pid, dpid in res["issues"]:
        print(f"  {issue:<22} accession={acc} order_patient={pid} image_patient={dpid}")
    errors = sum(1 for r in res["log"] if r[3] != "AA") + len(res["issues"])
    print(f"\n{errors} item(s) need attention" if errors else "\nAll interfaces OK")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
