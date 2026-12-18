"""Document verification module for VERA.

Applies document-type-specific security feature and format checks based on
the Indian Official Documents – Security Features & Verification Guide.

All checks are restricted to what is actually observable from a static image
(no UV light, hologram tilt, chip reads, or live portal lookups).  Each check
result is tagged with its assessment status so the caller knows exactly what
was verified vs. what was not assessable.

Public API
----------
verify_document(doc_type, extracted_fields, ocr_text, tampering, metadata)
    -> VerificationResult (TypedDict)
"""

from __future__ import annotations

import re
from typing import Any, TypedDict


# ---------------------------------------------------------------------------
# Result types
# ---------------------------------------------------------------------------

class ParameterCheck(TypedDict):
    parameter: str
    status: str        # "verified_present" | "verified_absent" | "not_assessable"
    notes: str


class VerificationResult(TypedDict):
    document_type: str
    parameter_checks: list[ParameterCheck]
    data_consistency: str          # "match" | "mismatch" | "not_applicable"
    red_flags: list[str]
    confidence: str                # "low" | "medium" | "high"
    recommended_next_step: str


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _check(parameter: str, status: str, notes: str = "") -> ParameterCheck:
    return ParameterCheck(parameter=parameter, status=status, notes=notes)


def _not_assessable(parameter: str, reason: str = "Cannot be determined from a static image/scan") -> ParameterCheck:
    return _check(parameter, "not_assessable", reason)


def _verified_present(parameter: str, notes: str = "") -> ParameterCheck:
    return _check(parameter, "verified_present", notes)


def _verified_absent(parameter: str, notes: str = "") -> ParameterCheck:
    return _check(parameter, "verified_absent", notes)


# ---------------------------------------------------------------------------
# Format validators (per official specs)
# ---------------------------------------------------------------------------

# Aadhaar: 12 consecutive digits; first digit not 0 or 1
_AADHAAR_RE = re.compile(r"^[2-9]\d{11}$")
# PAN: 5 uppercase letters + 4 digits + 1 uppercase letter
_PAN_RE = re.compile(r"^[A-Z]{5}[0-9]{4}[A-Z]$")
# EPIC (Voter ID): 3 uppercase letters + 7 digits
_EPIC_RE = re.compile(r"^[A-Z]{3}[0-9]{7}$")
# Passport number: 1 uppercase letter + 7 digits
_PASSPORT_NUM_RE = re.compile(r"^[A-Z][0-9]{7}$")
# Driving Licence: state code (2 letters) + RTO code (2 digits) + year (4 digits) + seq (7 digits) — simplified
_DL_RE = re.compile(r"^[A-Z]{2}[0-9A-Z]{8,18}$")


def _validate_id_number(doc_type: str, id_number: str | None) -> tuple[bool | None, str]:
    """Return (is_valid, notes). None means the number wasn't extracted."""
    if not id_number:
        return None, "ID number not extracted by OCR"
    num = id_number.strip().upper().replace(" ", "").replace("-", "")
    if doc_type == "aadhaar":
        ok = bool(_AADHAAR_RE.match(num))
        return ok, f"{'Valid' if ok else 'INVALID'} 12-digit Aadhaar format (must not start with 0/1)"
    if doc_type == "pan":
        ok = bool(_PAN_RE.match(num))
        return ok, f"{'Valid' if ok else 'INVALID'} PAN format (expected 5-letters + 4-digits + 1-letter, e.g. ABCDE1234F)"
    if doc_type == "voter_id":
        ok = bool(_EPIC_RE.match(num))
        return ok, f"{'Valid' if ok else 'INVALID'} EPIC format (expected 3-letters + 7-digits)"
    if doc_type == "passport":
        ok = bool(_PASSPORT_NUM_RE.match(num))
        return ok, f"{'Valid' if ok else 'INVALID'} passport number format (expected 1-letter + 7-digits)"
    if doc_type == "driving_licence":
        ok = bool(_DL_RE.match(num))
        return ok, f"{'Valid' if ok else 'INVALID'} DL number format"
    return None, "Format validation not implemented for this document type"


# ---------------------------------------------------------------------------
# Document-specific check lists
# ---------------------------------------------------------------------------

def _checks_aadhaar(
    fields: dict[str, Any],
    ocr_text: str,
    tampering: dict[str, Any],
    metadata: dict[str, Any],
) -> tuple[list[ParameterCheck], list[str], str]:
    checks: list[ParameterCheck] = []
    red_flags: list[str] = []

    # --- Format validation ---
    id_ok, id_notes = _validate_id_number("aadhaar", fields.get("id_number"))
    if id_ok is True:
        checks.append(_verified_present("12-digit Aadhaar number format", id_notes))
    elif id_ok is False:
        checks.append(_verified_absent("12-digit Aadhaar number format", id_notes))
        red_flags.append(f"Aadhaar number format violation: {id_notes}")
    else:
        checks.append(_verified_absent("12-digit Aadhaar number format", id_notes))

    # --- Key printed fields ---
    for field_name, label in [("name", "Holder name"), ("dob", "Date of birth"), ("gender", "Gender")]:
        if fields.get(field_name):
            checks.append(_verified_present(label, f"Extracted: {fields[field_name]}"))
        else:
            checks.append(_verified_absent(label, "Not extracted by OCR — field may be unclear/missing"))

    # --- UIDAI / issuing-authority text ---
    upper = ocr_text.upper()
    if "UIDAI" in upper or "UNIQUE IDENTIFICATION" in upper:
        checks.append(_verified_present("UIDAI issuing-authority text"))
    else:
        checks.append(_verified_absent("UIDAI issuing-authority text", "Header text not detected by OCR"))

    # --- QR code (can only check presence, not decode) ---
    checks.append(_not_assessable("Secure QR code scan & digital signature", "QR code decoding requires a live scanner — cannot verify UIDAI signature from a static image"))

    # --- Physical security features — not assessable from a flat photo ---
    for feature in ["Hologram (colour shift on tilt)", "Ghost image (secondary faint photo)", "Guilloché background pattern", "Micro-text printing"]:
        checks.append(_not_assessable(feature))

    # --- ELA tamper signal ---
    if tampering.get("suspicious_regions_detected"):
        checks.append(_verified_absent("No ELA tampering signal", f"Suspicious regions detected: {tampering.get('suspicious_regions', [])}"))
        red_flags.append("ELA analysis flagged suspicious image regions — possible digital editing")
    else:
        checks.append(_verified_present("No ELA tampering signal", "ELA analysis found no suspicious regions"))

    # --- Metadata ---
    if metadata.get("editing_software_detected"):
        red_flags.append(f"Editing software signature in metadata: {metadata.get('software', 'unknown')}")
        checks.append(_verified_absent("Clean image metadata", "Editing software detected in EXIF"))
    elif metadata.get("timestamp_anomaly"):
        red_flags.append("Metadata timestamp anomaly: modification date precedes capture date")
        checks.append(_verified_absent("Clean image metadata", "Timestamp anomaly in EXIF"))
    elif metadata.get("exif_present"):
        checks.append(_verified_present("No anomaly detected in available metadata"))
    else:
        checks.append(_not_assessable("Image metadata", "No EXIF data available"))

    # --- Confidence ---
    confidence = "high" if not red_flags and id_ok else ("medium" if id_ok else "low")
    return checks, red_flags, confidence


def _checks_pan(
    fields: dict[str, Any],
    ocr_text: str,
    tampering: dict[str, Any],
    metadata: dict[str, Any],
) -> tuple[list[ParameterCheck], list[str], str]:
    checks: list[ParameterCheck] = []
    red_flags: list[str] = []

    # --- Format validation ---
    id_ok, id_notes = _validate_id_number("pan", fields.get("id_number"))
    if id_ok is True:
        checks.append(_verified_present("PAN alphanumeric format (5L+4D+1L)", id_notes))
        # 4th character entity check
        pan = (fields.get("id_number") or "").strip().upper()
        if len(pan) == 10:
            valid_entities = set("PCHFATGB")
            entity_char = pan[3]
            if entity_char in valid_entities:
                checks.append(_verified_present("PAN 4th-character entity code", f"'{entity_char}' is a valid entity code"))
            else:
                checks.append(_verified_absent("PAN 4th-character entity code", f"'{entity_char}' is not a recognised entity code"))
                red_flags.append(f"PAN 4th character '{entity_char}' is not a valid entity code (P/C/H/F/A/T/G/B)")
    elif id_ok is False:
        checks.append(_verified_absent("PAN alphanumeric format (5L+4D+1L)", id_notes))
        red_flags.append(f"PAN format violation: {id_notes}")
    else:
        checks.append(_verified_absent("PAN alphanumeric format", id_notes))

    # --- Key fields ---
    for field_name, label in [("name", "Holder name"), ("dob", "Date of birth"), ("father_name", "Father's name")]:
        if fields.get(field_name):
            checks.append(_verified_present(label, f"Extracted: {fields[field_name]}"))
        else:
            checks.append(_verified_absent(label, "Not extracted by OCR"))

    # --- Issuing authority text ---
    upper = ocr_text.upper()
    if "INCOME TAX" in upper or "PERMANENT ACCOUNT" in upper:
        checks.append(_verified_present("Income Tax Department issuing-authority text"))
    else:
        checks.append(_verified_absent("Income Tax Department text", "Not detected by OCR"))

    # --- Not assessable ---
    for feature in ["Hologram (colour shift on tilt)", "Watermark (visible in transmitted light)", "QR code scan & Enhanced PAN QR verification", "Four security dots (back of card)"]:
        checks.append(_not_assessable(feature))

    # --- ELA + metadata (shared) ---
    if tampering.get("suspicious_regions_detected"):
        checks.append(_verified_absent("No ELA tampering signal"))
        red_flags.append("ELA flagged suspicious image regions")
    else:
        checks.append(_verified_present("No ELA tampering signal"))

    if metadata.get("editing_software_detected") or metadata.get("timestamp_anomaly"):
        checks.append(_verified_absent("Clean image metadata", "Editing software or timestamp anomaly in EXIF"))
        red_flags.append("Metadata anomaly detected")
    elif metadata.get("exif_present"):
        checks.append(_verified_present("No anomaly detected in available metadata"))
    else:
        checks.append(_not_assessable("Image metadata", "No EXIF data available"))

    confidence = "high" if not red_flags and id_ok else ("medium" if id_ok else "low")
    return checks, red_flags, confidence


def _checks_passport(
    fields: dict[str, Any],
    ocr_text: str,
    tampering: dict[str, Any],
    metadata: dict[str, Any],
) -> tuple[list[ParameterCheck], list[str], str]:
    checks: list[ParameterCheck] = []
    red_flags: list[str] = []

    id_ok, id_notes = _validate_id_number("passport", fields.get("id_number"))
    if id_ok is True:
        checks.append(_verified_present("Passport number format (1L+7D)", id_notes))
    elif id_ok is False:
        checks.append(_verified_absent("Passport number format", id_notes))
        red_flags.append(f"Passport number format violation: {id_notes}")
    else:
        checks.append(_verified_absent("Passport number", id_notes))

    # MRZ presence
    mrz = fields.get("mrz_lines", [])
    if mrz:
        checks.append(_verified_present("Machine-Readable Zone (MRZ) detected", f"{len(mrz)} MRZ line(s) found"))
    else:
        checks.append(_verified_absent("Machine-Readable Zone (MRZ)", "MRZ lines not detected by OCR — check image quality"))
        red_flags.append("MRZ not detected — required on all Indian passports")

    for field_name, label in [("name", "Holder name"), ("dob", "Date of birth"), ("nationality", "Nationality field"), ("issue_date", "Issue date"), ("expiry_date", "Expiry date")]:
        if fields.get(field_name):
            checks.append(_verified_present(label, f"Extracted: {fields[field_name]}"))
        else:
            checks.append(_verified_absent(label, "Not extracted by OCR"))

    upper = ocr_text.upper()
    if "REPUBLIC OF INDIA" in upper or "MINISTRY OF EXTERNAL" in upper:
        checks.append(_verified_present("Republic of India / MEA issuing-authority text"))
    else:
        checks.append(_verified_absent("Republic of India text", "Not detected by OCR"))

    for feature in ["Laser-engraved photograph", "Perforated passport number (light-through check)", "UV-reactive ink/fibres", "National emblem watermark", "e-Passport RFID chip (if applicable)"]:
        checks.append(_not_assessable(feature))

    if tampering.get("suspicious_regions_detected"):
        checks.append(_verified_absent("No ELA tampering signal"))
        red_flags.append("ELA flagged suspicious image regions on passport bio-page")
    else:
        checks.append(_verified_present("No ELA tampering signal"))

    if metadata.get("editing_software_detected") or metadata.get("timestamp_anomaly"):
        checks.append(_verified_absent("Clean image metadata"))
        red_flags.append("Metadata anomaly detected")
    elif metadata.get("exif_present"):
        checks.append(_verified_present("No anomaly detected in available metadata"))
    else:
        checks.append(_not_assessable("Image metadata", "No EXIF data available"))

    confidence = "high" if not red_flags and id_ok and mrz else ("medium" if id_ok else "low")
    return checks, red_flags, confidence


def _checks_driving_licence(
    fields: dict[str, Any],
    ocr_text: str,
    tampering: dict[str, Any],
    metadata: dict[str, Any],
) -> tuple[list[ParameterCheck], list[str], str]:
    checks: list[ParameterCheck] = []
    red_flags: list[str] = []

    id_ok, id_notes = _validate_id_number("driving_licence", fields.get("id_number"))
    if id_ok is True:
        checks.append(_verified_present("DL number format", id_notes))
    elif id_ok is False:
        checks.append(_verified_absent("DL number format", id_notes))
        red_flags.append(f"DL format violation: {id_notes}")
    else:
        checks.append(_verified_absent("DL number", id_notes))

    for field_name, label in [("name", "Holder name"), ("dob", "Date of birth"), ("issue_date", "Issue date"), ("expiry_date", "Expiry date")]:
        if fields.get(field_name):
            checks.append(_verified_present(label, f"Extracted: {fields[field_name]}"))
        else:
            checks.append(_verified_absent(label, "Not extracted by OCR"))

    upper = ocr_text.upper()
    if "DRIVING LICENCE" in upper or "DRIVING LICENSE" in upper or "TRANSPORT" in upper:
        checks.append(_verified_present("Driving Licence / Transport issuing-authority text"))
    else:
        checks.append(_verified_absent("DL issuing-authority text", "Not detected by OCR"))

    for feature in ["Smart-card chip data", "QR code scan vs. Sarathi database", "Physical card dimensions (85.6×54mm PVC)"]:
        checks.append(_not_assessable(feature))

    if tampering.get("suspicious_regions_detected"):
        checks.append(_verified_absent("No ELA tampering signal"))
        red_flags.append("ELA flagged suspicious image regions")
    else:
        checks.append(_verified_present("No ELA tampering signal"))

    if metadata.get("editing_software_detected") or metadata.get("timestamp_anomaly"):
        checks.append(_verified_absent("Clean image metadata"))
        red_flags.append("Metadata anomaly detected")
    elif metadata.get("exif_present"):
        checks.append(_verified_present("No anomaly detected in available metadata"))
    else:
        checks.append(_not_assessable("Image metadata", "No EXIF data available"))

    confidence = "high" if not red_flags and id_ok else ("medium" if id_ok else "low")
    return checks, red_flags, confidence


def _checks_unknown(
    fields: dict[str, Any],
    ocr_text: str,
    tampering: dict[str, Any],
    metadata: dict[str, Any],
) -> tuple[list[ParameterCheck], list[str], str]:
    checks: list[ParameterCheck] = []
    red_flags: list[str] = []
    checks.append(_verified_absent("Document type identification", "Could not confidently identify document type from OCR text"))
    red_flags.append("Document type not recognised — cannot apply document-specific verification rules")
    if tampering.get("suspicious_regions_detected"):
        red_flags.append("ELA flagged suspicious image regions")
    return checks, red_flags, "low"


# ---------------------------------------------------------------------------
# Recommended next steps per document type
# ---------------------------------------------------------------------------

_NEXT_STEPS: dict[str, str] = {
    "aadhaar": "Verify the 12-digit number and QR code signature via the UIDAI resident portal (uidai.gov.in) or mAadhaar app before accepting",
    "pan": "Verify PAN status via the Income Tax e-filing portal 'Know Your PAN' feature; scan QR code with the Enhanced PAN QR Code Reader app (Protean/NSDL)",
    "passport": "Verify passport number + DOB via the Passport Seva portal (passportindia.gov.in) or mPassport Seva app; optionally cross-check via DigiLocker PVR",
    "voter_id": "Verify EPIC number via Electoral Search on the National Voter Service Portal (voters.eci.gov.in)",
    "driving_licence": "Verify DL number + DOB via Sarathi Parivahan portal (parivahan.gov.in) — 'DL Search' tab",
    "unknown": "Identify document type manually, then apply the appropriate official portal verification",
}


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def verify_document(
    doc_type: str,
    extracted_fields: dict[str, Any],
    ocr_text: str,
    tampering: dict[str, Any],
    metadata: dict[str, Any],
) -> VerificationResult:
    """Run document-type-specific verification checks.

    Parameters
    ----------
    doc_type:
        Normalised document type string from OCR extractor
        (e.g. "aadhaar", "pan", "passport", "driving_licence", "unknown").
    extracted_fields:
        Dict of OCR-extracted key fields (name, dob, id_number, etc.).
    ocr_text:
        Raw OCR text for keyword/pattern checks.
    tampering:
        Output dict from tamper_detector.analyze_tampering().
    metadata:
        Output dict from metadata_forensics.analyze_metadata().

    Returns
    -------
    VerificationResult TypedDict.
    """
    dispatch = {
        "aadhaar": _checks_aadhaar,
        "pan": _checks_pan,
        "passport": _checks_passport,
        "driving_licence": _checks_driving_licence,
    }

    fn = dispatch.get(doc_type, _checks_unknown)
    parameter_checks, red_flags, confidence = fn(extracted_fields, ocr_text, tampering, metadata)

    # Cross-document consistency note (can only be done programmatically if
    # multiple documents are submitted — flag as not assessable for now)
    parameter_checks.append(_not_assessable(
        "Cross-document consistency (name/DOB/address vs. other IDs)",
        "Only one document submitted — cross-checking against other ID documents requires additional uploads",
    ))

    return VerificationResult(
        document_type=doc_type,
        parameter_checks=parameter_checks,
        data_consistency="not_applicable",  # QR decode not available; set by caller if QR data present
        red_flags=red_flags,
        confidence=confidence,
        recommended_next_step=_NEXT_STEPS.get(doc_type, _NEXT_STEPS["unknown"]),
    )
