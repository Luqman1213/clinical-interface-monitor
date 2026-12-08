from datetime import datetime
from pathlib import Path

import pytest

from cimon import dicom, hl7, monitor

SAMPLES = Path(__file__).resolve().parents[1] / "samples"
ADT = (SAMPLES / "hl7" / "01_adt_a01_admission.hl7").read_text()


def test_parse_fields_and_components():
    m = hl7.Message.parse(ADT)
    assert m.message_type == "ADT^A01"
    assert m.control_id == "MSG0001"
    assert m.patient_id == "PAT1001"
    assert m.get("PID-5.1") == "Muster" and m.get("PID-5.2") == "Anna"
    assert m.get("MSH-1") == "|"
    assert m.get("ZZZ-1") == ""


def test_valid_message_gets_aa_ack():
    m = hl7.Message.parse(ADT)
    assert hl7.validate(m) == []
    ack = hl7.build_ack(m, [], now=datetime(2026, 12, 8, 9, 15))
    msh, msa = ack.strip().split("\r")
    assert msh.split("|")[8] == "ACK^A01"
    assert msa == "MSA|AA|MSG0001|"


def test_invalid_message_errors_and_ae():
    m = hl7.Message.parse((SAMPLES / "hl7" / "05_adt_a01_invalid.hl7").read_text())
    errs = hl7.validate(m)
    assert "PID-3.1 is empty" in errs
    assert any("EVN-2 has invalid date" in e for e in errs)
    assert "|AE|" in hl7.build_ack(m, errs)


def test_unsupported_type_rejected():
    m = hl7.Message.parse((SAMPLES / "hl7" / "06_siu_unsupported.hl7").read_text())
    assert "|AR|" in hl7.build_ack(m, hl7.validate(m))


@pytest.mark.parametrize("value, ok", [("20261208", True), ("202612080915", True), ("20261208091500+0100", True),
                                       ("20261308", False), ("2026-12-08", False)])
def test_hl7_dates(value, ok):
    assert hl7._valid_ts(value) is ok


def test_not_hl7_raises():
    with pytest.raises(hl7.HL7Error):
        hl7.Message.parse("PID|1||X")


def test_mllp_roundtrip():
    framed = hl7.mllp_frame(ADT)
    assert framed[:1] == b"\x0b" and framed[-2:] == b"\x1c\x0d"
    assert hl7.mllp_unframe(framed) == ADT


def test_dicom_roundtrip(tmp_path):
    attrs = {"PatientID": "P1", "AccessionNumber": "A1", "Modality": "CT", "StudyDate": "20261208",
             "PatientName": "Muster^Anna", "StudyInstanceUID": "1.2.3.4"}
    dicom.write_minimal(tmp_path / "x.dcm", attrs)
    assert dicom.read_header(tmp_path / "x.dcm") == attrs


def test_non_dicom_file_rejected(tmp_path):
    (tmp_path / "x.dcm").write_bytes(b"hello")
    with pytest.raises(dicom.DicomError):
        dicom.read_header(tmp_path / "x.dcm")


def test_end_to_end_monitor_finds_all_problems():
    res = monitor.run(SAMPLES)
    codes = {file: code for file, _, _, code, _ in res["log"]}
    assert codes["05_adt_a01_invalid.hl7"] == "AE"
    assert codes["06_siu_unsupported.hl7"] == "AR"
    assert sum(c == "AA" for c in codes.values()) == 5
    assert {(i[0], i[1]) for i in res["issues"]} == {
        ("ORDER_WITHOUT_IMAGES", "ACC5003"),
        ("IMAGES_WITHOUT_ORDER", "ACC5009"),
        ("PATIENT_ID_MISMATCH", "ACC5002"),
    }
