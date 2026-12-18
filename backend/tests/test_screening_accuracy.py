import pytest
from PIL import Image

from backend.modules import metadata_forensics as metadata
from backend.modules.checksum_validator import (
    _verhoeff_check_digit, mrz_check_digit, validate_aadhaar, validate_document_number,
    validate_passport_mrz,
)
from backend.modules.document_classifier import classify_document_type
from backend.modules.ocr_extractor import extract_fields


def passport_lines(optional="<" * 14, optional_digit="<", dob="900101"):
    header = "P<INDTEST<<EXAMPLE".ljust(44, "<")
    def checked(value):
        return value + str(mrz_check_digit(value))
    number = checked("T0000001<")
    birth = checked(dob)
    expiry = checked("300101")
    extra = optional + optional_digit
    composite = str(mrz_check_digit(number + birth + expiry + extra))
    return [header, number + "IND" + birth + "F" + expiry + extra + composite]


@pytest.mark.parametrize("digit", ["<", "0"])
def test_unused_optional_field_in_passport(digit):
    assert validate_passport_mrz(passport_lines(optional_digit=digit))["checksum_valid"]


def test_invalid_optional_digit_even_with_matching_composite():
    lines = passport_lines(optional="TEST".ljust(14, "<"), optional_digit="<")
    assert not validate_passport_mrz(lines)["checksum_valid"]
    assert "s2:mrz_checksum_valid" not in classify_document_type("\n".join(lines))["signals"]


def test_passport_number_must_agree_with_printed_number():
    result = validate_document_number("passport", "T0000002", passport_lines())
    assert result["checks"]["printed_number"] is False
    assert not result["checksum_valid"]


def test_impossible_passport_date_even_when_digits_match():
    assert not validate_passport_mrz(passport_lines(dob="900231"))["checksum_valid"]


def test_passthrough_of_bad_passport_header_is_rejected():
    lines = passport_lines()
    lines[0] = "X" * 44
    assert not validate_passport_mrz(lines)["checksum_valid"]


def test_aadhaar_prefix_and_separators():
    prefix = "12345678901"
    assert not validate_aadhaar(prefix + str(_verhoeff_check_digit(prefix)))["checksum_valid"]
    prefix = "23456789012"
    number = prefix + str(_verhoeff_check_digit(prefix))
    assert validate_aadhaar("-".join((number[:4], number[4:8], number[8:])))["checksum_valid"]
    assert not validate_aadhaar("²" * 12)["checksum_valid"]


def test_vid_is_not_extracted_as_aadhaar():
    assert "id_number" not in extract_fields("VID: 2222 3333 4444 5555", "aadhaar")


def test_birth_date_is_not_inferred_from_issue_or_expiry():
    fields = extract_fields("Driving Licence\nIssue Date: 01/02/2020\nValid Until: 01/02/2030", "driving_licence")
    assert fields["issue_date"] == "01/02/2020"
    assert "dob" not in fields


def test_calendar_date_required_for_dob():
    assert "dob" not in extract_fields("DOB: 31/02/1990", "pan")
    assert extract_fields("DOB: 29/02/2000", "pan")["dob"] == "29/02/2000"


def test_later_save_is_not_a_timestamp_anomaly():
    exif = {"DateTimeOriginal": "2024:01:01 12:00:00", "DateTime": "2024:01:01 13:00:00"}
    assert not metadata._check_timestamp_anomaly(exif)[0]
    exif["DateTime"] = "2024:01:01 11:00:00"
    assert metadata._check_timestamp_anomaly(exif)[0]


def test_nested_capture_time_and_multiple_software_tags(tmp_path):
    path = tmp_path / "sample.jpg"
    exif = Image.Exif()
    exif[305] = "Camera firmware"
    exif[11] = "GIMP"
    exif[306] = "2024:01:01 11:00:00"
    exif[34665] = {36867: "2024:01:01 12:00:00"}
    Image.new("RGB", (32, 32)).save(path, exif=exif)
    result = metadata.analyze_metadata(str(path))
    assert result["editing_software_detected"] == "GIMP"
    assert result["timestamp_anomaly"]


def test_absent_metadata_is_inconclusive(tmp_path):
    path = tmp_path / "scan.png"
    Image.new("RGB", (32, 32)).save(path)
    result = metadata.analyze_metadata(str(path))
    assert not result["flags"]
    assert not result["verdict"].startswith("FLAG")


def test_two_document_signatures_do_not_select_one_winner():
    text = "Aadhaar UIDAI\n2222 3333 4444\nDate of Birth\nIncome Tax Department\nABCPA1234F"
    result = classify_document_type(text)
    assert result["tier"] == "ambiguous"
    assert set(result["ambiguous_candidates"]) == {"aadhaar", "pan"}


def test_capture_and_save_in_different_timezones():
    exif = {"DateTimeOriginal": "2024:01:01 12:00:00", "OffsetTimeOriginal": "+05:30",
            "DateTime": "2024:01:01 07:00:00", "OffsetTime": "+00:00"}
    assert not metadata._check_timestamp_anomaly(exif)[0]


def test_truncated_jpeg_returns_input_error():
    from io import BytesIO
    from fastapi import HTTPException, UploadFile
    from backend.main import _save_upload

    jpeg = BytesIO()
    Image.new("RGB", (128, 128)).save(jpeg, format="JPEG")
    upload = UploadFile(BytesIO(jpeg.getvalue()[:-30]), filename="scan.jpg")
    with pytest.raises(HTTPException) as error:
        _save_upload(upload)
    assert error.value.status_code == 422
