# Clinical Interface Monitor – HL7 & DICOM

[![CI](https://github.com/Luqman1213/clinical-interface-monitor/actions/workflows/ci.yml/badge.svg)](https://github.com/Luqman1213/clinical-interface-monitor/actions/workflows/ci.yml)

Werkzeug für das **Applikationsmanagement im Spital**: überwacht HL7-Schnittstellen zwischen KIS, RIS
und Labor und gleicht radiologische Aufträge mit den DICOM-Studien ab. Ohne externe Bibliotheken, nur Python.

## Funktionen

| Bereich | Was geprüft wird |
|---|---|
| **HL7 v2.5** | Parser für Segmente, Felder, Komponenten (`PID-5.1`); Nachrichtentypen ADT^A01, ADT^A08, ORM^O01, ORU^R01 |
| Validierung | Pflichtsegmente und -felder pro Nachrichtentyp, gültige Datumsfelder, Message Control ID |
| ACK | Antwort wie ein empfangendes System: **AA** akzeptiert, **AE** Fehler, **AR** abgelehnt (Typ nicht unterstützt) |
| MLLP | Framing für HL7 über TCP (`0x0B … 0x1C 0x0D`) |
| **DICOM** | Lesen der Kopfdaten (Patient ID, Accession Number, Modalität, Study UID) aus DICOM-Dateien |
| Datenbank | Nachrichtenprotokoll und Studien in SQLite |
| Abgleich (SQL) | Auftrag ohne Bilder, Bilder ohne Auftrag, **gleiche Accession Number mit anderer Patienten-ID** (Patientensicherheit) |

## Beispiel

```bash
python -m cimon.monitor samples --db monitor.sqlite
```

```
HL7 messages
  AA  01_adt_a01_admission.hl7     ADT^A01   MSG0001
  AA  02_orm_o01_order_thorax.hl7  ORM^O01   MSG0002
  ...
  AE  05_adt_a01_invalid.hl7       ADT^A01   MSG0005    PID-3.1 is empty; EVN-2 has invalid date/time '20261308101500'
  AR  06_siu_unsupported.hl7       SIU^S12   MSG0006    message type SIU^S12 not supported by this interface

Order / image reconciliation
  IMAGES_WITHOUT_ORDER   accession=ACC5009 order_patient=None image_patient=PAT1009
  ORDER_WITHOUT_IMAGES   accession=ACC5003 order_patient=PAT1004 image_patient=None
  PATIENT_ID_MISMATCH    accession=ACC5002 order_patient=PAT1002 image_patient=PAT1001
```

## Einsatz im Applikationsbetrieb

* **Störungsanalyse:** Bei einer Meldung «Befund nicht im KIS» zeigt das Protokoll, ob die Nachricht kam und
  welche Pflichtfelder fehlten (AE mit Fehlertext).
* **Täglicher Abgleich:** Aufträge ohne Bilder (Untersuchung nicht durchgeführt oder falsch zugeordnet) und
  Bilder ohne Auftrag werden sichtbar, bevor Ärztinnen und Ärzte sie vermissen.
* **Patientensicherheit:** Eine Studie mit derselben Accession Number, aber anderer Patienten-ID, wird sofort
  gemeldet.

## Tests

14 Tests (pytest), laufen bei jedem Push in GitHub Actions: Parser, Validierung, ACK-Codes, Datumsformate,
MLLP, DICOM lesen/schreiben und ein End-to-End-Lauf über die Beispieldaten.

```bash
pip install pytest && pytest -q
```

Alle Patientendaten sind fiktiv. Vereinfachte Implementierung zu Lern- und Demonstrationszwecken; im
produktiven Betrieb übernehmen eine Integrationsengine und ein PACS diese Aufgaben.

---

**English:** Python tool for clinical application management: HL7 v2 parsing, validation and ACK (AA/AE/AR),
MLLP framing, minimal DICOM header reader, SQLite message log and SQL reconciliation of radiology orders vs.
DICOM studies (missing images, unmatched studies, patient ID mismatch). 14 tests in CI, no dependencies.
