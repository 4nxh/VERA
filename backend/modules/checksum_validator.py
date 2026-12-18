"""Format and checksum validation for Indian identity document numbers."""

from datetime import datetime
import re
from typing import Any

# Standard Verhoeff multiplication, permutation, and inverse tables.
_D = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 2, 3, 4, 0, 6, 7, 8, 9, 5),
    (2, 3, 4, 0, 1, 7, 8, 9, 5, 6),
    (3, 4, 0, 1, 2, 8, 9, 5, 6, 7),
    (4, 0, 1, 2, 3, 9, 5, 6, 7, 8),
    (5, 9, 8, 7, 6, 0, 4, 3, 2, 1),
    (6, 5, 9, 8, 7, 1, 0, 4, 3, 2),
    (7, 6, 5, 9, 8, 2, 1, 0, 4, 3),
    (8, 7, 6, 5, 9, 3, 2, 1, 0, 4),
    (9, 8, 7, 6, 5, 4, 3, 2, 1, 0),
)
_P = (
    (0, 1, 2, 3, 4, 5, 6, 7, 8, 9),
    (1, 5, 7, 6, 2, 8, 3, 0, 9, 4),
    (5, 8, 0, 3, 7, 9, 6, 1, 4, 2),
    (8, 9, 1, 6, 0, 4, 3, 5, 2, 7),
    (9, 4, 5, 3, 1, 2, 6, 8, 7, 0),
    (4, 2, 8, 6, 5, 7, 3, 9, 0, 1),
    (2, 7, 9, 3, 8, 0, 6, 4, 1, 5),
    (7, 0, 4, 6, 9, 1, 3, 2, 5, 8),
)
_INV = (0, 4, 3, 2, 1, 5, 6, 7, 8, 9)


def verhoeff_check(number: str) -> bool:
    """Return whether all digits, including the check digit, pass Verhoeff."""
    if not re.fullmatch(r"[0-9]{12}", number):
        return False
    state = 0
    for position, digit in enumerate(reversed(number)):
        state = _D[state][_P[position % 8][int(digit)]]
    return state == 0


def _verhoeff_check_digit(first_eleven: str) -> int:
    state = 0
    for position, digit in enumerate(reversed(first_eleven), start=1):
        state = _D[state][_P[position % 8][int(digit)]]
    return _INV[state]


def validate_aadhaar(number: str | None) -> dict[str, Any]:
    normalized = re.sub(r"[ -]", "", (number or "").strip())
    digit_valid = verhoeff_check(normalized)
    format_valid = bool(re.fullmatch(r"[2-9][0-9]{11}", normalized))
    valid = format_valid and digit_valid
    expected = None
    computed = None
    if re.fullmatch(r"[0-9]{12}", normalized):
        computed = _verhoeff_check_digit(normalized[:11])
        expected = int(normalized[-1])
    return {
        "checksum_valid": valid,
        "check_type": "verhoeff",
        "format_valid": format_valid,
        "verhoeff_valid": digit_valid,
        "expected_check_digit": expected,
        "computed_check_digit": computed,
        "verdict": "PASS - Aadhaar number passes Verhoeff validation" if valid else "FAIL - Aadhaar number failed format or check-digit validation",
    }


_PAN_TYPES = set("PCH FATBLJG".replace(" ", ""))


def validate_pan(number: str | None) -> dict[str, Any]:
    normalized = (number or "").replace(" ", "").upper()
    pattern_valid = bool(re.fullmatch(r"[A-Z]{5}[0-9]{4}[A-Z]", normalized))
    holder_type_valid = pattern_valid and normalized[3] in _PAN_TYPES
    valid = pattern_valid and holder_type_valid
    return {
        "checksum_valid": valid,
        "check_type": "pan-format",
        "pattern_valid": pattern_valid,
        "holder_type_code": normalized[3] if pattern_valid else None,
        "holder_type_valid": holder_type_valid,
        "verdict": "PASS - PAN format and holder type are valid" if valid else "FAIL - PAN format or holder type is invalid",
    }


def validate_driving_licence(number: str | None) -> dict[str, Any]:
    normalized = re.sub(r"[\s-]+", "", number or "").upper()
    valid = bool(re.fullmatch(r"[A-Z]{2}[0-9A-Z]{8,18}", normalized))
    return {
        "checksum_valid": valid,
        "check_type": "state-rto-format",
        "verdict": "PASS - DL state/RTO format looks plausible" if valid else "FLAG - DL number needs manual review",
    }


def mrz_check_digit(value: str) -> int:
    weights = (7, 3, 1)
    total = 0
    for index, char in enumerate(value):
        if char == "<":
            numeric = 0
        elif char.isdigit():
            numeric = int(char)
        elif "A" <= char <= "Z":
            numeric = ord(char) - ord("A") + 10
        else:
            raise ValueError(f"Unsupported MRZ character: {char!r}")
        total += numeric * weights[index % 3]
    return total % 10


def _mrz_calendar_date(value: str) -> bool:
    # Only month/day validity is assessable without resolving the century.
    try:
        datetime.strptime("20" + value, "%Y%m%d")
        return value.isascii() and value.isdigit() and len(value) == 6
    except ValueError:
        return False


def validate_passport_mrz(lines: list[str] | None, printed_number: str | None = None) -> dict[str, Any]:
    checks: dict[str, bool] = {}
    if lines and len(lines) == 2:
        header, line = (part.strip().upper() for part in lines)
        checks["header"] = bool(re.fullmatch(r"P[A-Z<]IND[A-Z<]{39}", header) and header[5:].strip("<"))
        if re.fullmatch(r"[A-Z0-9<]{44}", line):
            # ICAO Doc 9303 part 4, sections 4.2.2.2 and 4.2.4 (TD3).
            fields = {"passport_number": (0, 9), "dob": (13, 19), "expiry": (21, 27)}
            for key, (start, end) in fields.items():
                checks[key] = line[end] == str(mrz_check_digit(line[start:end]))
            checks["identity_fields"] = bool(line[:9].strip("<")) and line[10:13] == "IND" and line[20] in "MF<"
            checks["calendar_dates"] = _mrz_calendar_date(line[13:19]) and _mrz_calendar_date(line[21:27])
            optional = line[28:42]
            checks["optional_data"] = (
                line[42] == str(mrz_check_digit(optional))
                or (optional == "<" * 14 and line[42] == "<")
            )
            composite = line[:10] + line[13:20] + line[21:43]
            checks["composite"] = line[43] == str(mrz_check_digit(composite))
            if printed_number:
                checks["printed_number"] = printed_number.strip().upper() == line[:9].rstrip("<")
        else:
            checks["line_length_and_characters"] = False
    valid = bool(checks) and all(checks.values())
    failed = ", ".join(key.replace("_", " ") for key, ok in checks.items() if not ok)
    reason = failed or "two complete MRZ lines required"
    verdict = "PASS - Passport MRZ checks passed" if valid else f"REVIEW - Passport MRZ: {reason}"
    return {"checksum_valid": valid, "check_type": "mrz", "checks": checks, "verdict": verdict}


def validate_document_number(doc_type: str, number: str | None, mrz_lines: list[str] | None = None) -> dict[str, Any]:
    if doc_type == "aadhaar":
        return validate_aadhaar(number)
    if doc_type == "pan":
        return validate_pan(number)
    if doc_type == "passport":
        return validate_passport_mrz(mrz_lines, number)
    if doc_type == "driving_licence":
        return validate_driving_licence(number)
    return {"checksum_valid": False, "check_type": "unknown", "verdict": "FLAG - Document number could not be validated"}
