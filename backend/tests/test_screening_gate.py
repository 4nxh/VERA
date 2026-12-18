import pytest
from fastapi import HTTPException

from backend import main
from backend.modules import ocr_extractor
from backend.modules.checksum_validator import validate_passport_mrz


@pytest.mark.parametrize("text", [
    "", "A sunny afternoon at the beach", "ABCPA1234F",
    "Income Tax Department", "Invoice ABCPA1234F Date of Birth",
    "Income Tax Department ABCPA1234F",
])
def test_unsupported_upload_stops_before_forensics(monkeypatch, text):
    monkeypatch.setattr(ocr_extractor, "extract_text", lambda path: (text, 0.9))
    monkeypatch.setattr(main, "detect_provenance", lambda path: pytest.fail("Unexpected forensic analysis"))
    with pytest.raises(HTTPException) as error:
        main._run_screening("unused")
    assert error.value.status_code == 422


def test_readable_document_passes_gate(monkeypatch):
    text = "Income Tax Department\nPermanent Account Number\nABCPA1234F\nDate of Birth 01/01/1990"
    monkeypatch.setattr(ocr_extractor, "extract_text", lambda path: (text, 0.9))
    assert main.supports_screening(ocr_extractor.extract_document("unused"))


def test_uncertain_read_is_flagged(monkeypatch):
    text = "Income Tax Department\nABCPA1234F\nDate of Birth 01/01/1990"
    monkeypatch.setattr(ocr_extractor, "extract_text", lambda path: (text, 0.1))
    assert not main.supports_screening(ocr_extractor.extract_document("unused"))


def test_malformed_passport_check_digit_is_flagged():
    assert not validate_passport_mrz(["P<IND", "<" * 44])["checksum_valid"]

def test_printed_labels_with_missing_spaces(monkeypatch):
    text = "IncomeTaxDepartment\nABCPA1234F\nFATHER'SNAME"
    monkeypatch.setattr(ocr_extractor, "extract_text", lambda path: (text, 0.9))
    assert main.supports_screening(ocr_extractor.extract_document("unused"))
