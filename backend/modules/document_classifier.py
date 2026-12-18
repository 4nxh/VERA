"""Document-Type Classification & Routing — VERA backend module.

Implements the spec in document_type_classification_and_routing_spec.md.

Architecture
------------
  OCR text + layout signals
      │
      ▼
  classify_document_type(text)  →  ClassificationResult
      │
      ▼
  route_to_checklist(result)    →  "aadhaar" | "pan" | "driving_licence"
                                   "voter_id" | "passport" | "unknown"

Public API
----------
classify_document_type(text: str) -> ClassificationResult
    Run the full scored classification pipeline (MRZ short-circuit → S2 regex →
    S1/S3 marker scoring → disqualifiers → tier decision).

route_to_checklist(result: ClassificationResult) -> str
    Strict 1:1 lookup — returns the doc_type string, or "unknown" if the result
    is Low / Ambiguous.  Never guesses.

ClassificationResult (TypedDict) exposes:
    doc_type, confidence, tier, secondary_review_recommended,
    ambiguous_candidates, signals, per_type_scores, reason_code
"""

from __future__ import annotations

import re
from typing import TypedDict

# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

class ClassificationResult(TypedDict):
    doc_type: str                        # "aadhaar" | "pan" | "driving_licence" |
                                         # "voter_id" | "passport" | "unknown"
    confidence: float                    # 0.0 – 1.0 for the winning type
    tier: str                            # "high" | "medium" | "ambiguous" | "low"
    secondary_review_recommended: bool
    ambiguous_candidates: list[str]
    signals: list[str]
    per_type_scores: dict[str, float]    # raw score per type (for audit trail)
    reason_code: str                     # "ok" | "low_confidence" | "multi_type_match" |
                                         # "mrz_parse_failed" | "ocr_quality_low"


# ---------------------------------------------------------------------------
# Section 1 — Signature library
# ---------------------------------------------------------------------------

# S1 — Anchor markers (issuing-authority strings)
_S1: dict[str, list[str]] = {
    "aadhaar": [
        "UIDAI", "UNIQUE IDENTIFICATION AUTHORITY", "GOVERNMENT OF INDIA",
        "\u0906\u0927\u093e\u0930",  # Hindi: आधार
        "UNIQUE IDENTIFICATION",
    ],
    "pan": [
        "INCOME TAX DEPARTMENT", "PERMANENT ACCOUNT NUMBER", "INCOME TAX",
        "\u0906\u092f\u0915\u0930 \u0935\u093f\u092d\u093e\u0917",  # Hindi: आयकर विभाग
        "NSDL", "UTIITSL",
    ],
    "driving_licence": [
        "DRIVING LICENCE", "DRIVING LICENSE", "UNION OF INDIA",
        "TRANSPORT DEPARTMENT", "MOTOR VEHICLES", "FORM 6", "RTO",
        "REGIONAL TRANSPORT",
    ],
    "voter_id": [
        "ELECTION COMMISSION OF INDIA", "ELECTOR'S PHOTO IDENTITY CARD",
        "EPIC", "ELECTORAL",
        "\u092d\u093e\u0930\u0924 \u0928\u093f\u0930\u094d\u0935\u093e\u091a\u0928 \u0906\u092f\u094b\u0917",  # Hindi
    ],
    "passport": [
        "REPUBLIC OF INDIA", "MINISTRY OF EXTERNAL AFFAIRS",
        "PASSPORT", "MEA", "PASSPORT SEVA",
    ],
}

# S2 — ID-number regex patterns (string patterns, compiled below)
_S2_PATTERNS: dict[str, list[str]] = {
    "aadhaar": [
        r"\b\d{4}[ -]?\d{4}[ -]?\d{4}\b",           # full grouped: XXXX XXXX XXXX
        r"\bXXXX\sXXXX\s\d{4}\b",              # masked variant
        r"\b\d{4}\s\d{4}\s\d{4}\s\d{4}\b",    # VID: 16-digit grouped
    ],
    "pan": [
        r"\b[A-Z]{5}[0-9]{4}[A-Z]\b",
    ],
    "driving_licence": [
        # Generic: state-code (2L) + RTO (2D) + sep + rest
        r"\b[A-Z]{2}[\s\-]?\d{2}[\s\-]?\d{4}[\s\-]?\d{7}\b",
        r"\b[A-Z]{2}\d{2}\s?\d{11}\b",
        r"\b[A-Z]{2}-\d{2}-\d{4}-\d{7}\b",
    ],
    "voter_id": [
        r"\b[A-Z]{3}\d{7}\b",                 # standard EPIC
        r"\b[A-Z]{2,3}[/\-]?\d{6,7}\b",       # legacy/state variants
    ],
    "passport": [
        r"\b[A-Z][0-9]{7}\b",                 # passport number
        r"^P<IND",                             # MRZ line 1 prefix
    ],
}

_S2_COMPILED: dict[str, list[re.Pattern]] = {
    doc: [re.compile(p, re.MULTILINE | re.IGNORECASE) for p in pats]
    for doc, pats in _S2_PATTERNS.items()
}

# S3 — Structural/layout markers
_S3: dict[str, list[str]] = {
    "aadhaar": [
        "SECURE QR", "YEAR OF BIRTH", "S/O", "D/O", "W/O",
        "ENROLLMENT NO", "ENROLMENT NO", "VID",
    ],
    "pan": [
        "FATHER'S NAME", "FATHER NAME", "DATE OF BIRTH", "SIGNATURE",
        "HOLOGRAM",
    ],
    "driving_licence": [
        "CLASS OF VEHICLE", "LMV", "MCWG", "HMV", "TRANS",
        "VALIDITY", "BLOOD GROUP", "VEHICLE CLASS",
        "COV", "COV DT",
    ],
    "voter_id": [
        "ASSEMBLY CONSTITUENCY", "PARLIAMENTARY CONSTITUENCY",
        "AGE AS ON", "HUSBAND'S NAME", "PART NO", "POLLING STATION",
    ],
    "passport": [
        "TYPE", "CODE", "PLACE OF BIRTH", "PLACE OF ISSUE",
        "DATE OF ISSUE", "DATE OF EXPIRY", "NATIONALITY",
    ],
}

# MRZ patterns — checksum-valid MRZ is the short-circuit rule for passport
_MRZ_LINE_RE = re.compile(r"^[A-Z0-9<]{30,44}$", re.MULTILINE)
_MRZ_P_IND_RE = re.compile(r"P<IND", re.IGNORECASE)

# Scoring weights (from spec Section 2)
_W1 = 1    # per S1 marker (cap 3)
_W2_FULL = 5
_W2_PARTIAL = 2
_W3 = 1    # per S3 marker (cap 4)

# Max attainable raw score per type (used to normalise to 0–1)
_MAX_RAW = _W1 * 3 + _W2_FULL + _W3 * 4  # = 3 + 5 + 4 = 12

# Confidence thresholds
_THRESHOLD_HIGH = 0.75
_THRESHOLD_MEDIUM = 0.40
_AMBIGUITY_DELTA = 0.10   # if top-2 within this delta and both >= MEDIUM → ambiguous


# ---------------------------------------------------------------------------
# MRZ checksum validation (ICAO 9303 composite)
# ---------------------------------------------------------------------------

_MRZ_CHAR_VALUES = {c: i for i, c in enumerate(
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
)}

def _mrz_check_digit(field: str) -> int:
    weights = [7, 3, 1]
    total = 0
    for i, ch in enumerate(field):
        total += _MRZ_CHAR_VALUES.get(ch, 0) * weights[i % 3]
    return total % 10


def _validate_mrz(text: str) -> bool:
    """Return True if two MRZ lines are present and the first passes P<IND check."""
    lines = [ln.strip() for ln in text.splitlines()
             if re.match(r"^[A-Z0-9<]{30,44}$", ln.strip())]
    if len(lines) < 2:
        return False
    # Quick structural checks on line 1
    line1 = lines[-2] if len(lines) >= 2 else lines[0]
    if len(line1) != 44 or not line1.startswith("P<IND") or "<<" not in line1[5:]:
        return False
    # Check digit on passport number (positions 44–52 of line 2, chars 0-8+check)
    try:
        line2 = lines[-1]
        if (len(line2) != 44 or line2[10:13] != "IND"
                or not line2[13:19].isdigit() or not line2[21:27].isdigit()):
            return False
        # Passport number field (0:9) + check (9)
        pn_check_ok = _mrz_check_digit(line2[0:9]) == int(line2[9])
        return pn_check_ok
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Main classification pipeline
# ---------------------------------------------------------------------------

def classify_document_type(text: str) -> ClassificationResult:
    """Run the full scored classification pipeline.

    Follows the spec order:
    1. MRZ short-circuit
    2. S2 regex sweep
    3. S1/S3 marker scoring
    4. Disqualifier check
    5. Tier decision
    """
    upper = text.upper()
    signals: list[str] = []
    raw_scores: dict[str, float] = {t: 0.0 for t in _S2_PATTERNS}

    # -------------------------------------------------------------------------
    # Step 1 — MRZ short-circuit
    # -------------------------------------------------------------------------
    if _validate_mrz(text):
        signals.append("s2:mrz_checksum_valid")
        return ClassificationResult(
            doc_type="passport",
            confidence=1.0,
            tier="high",
            secondary_review_recommended=False,
            ambiguous_candidates=[],
            signals=signals,
            per_type_scores={**raw_scores, "passport": 1.0},
            reason_code="ok",
        )

    # MRZ lines present but checksum fails → note as signal
    if _MRZ_LINE_RE.search(upper):
        signals.append("s2:mrz_present_checksum_failed")

    # -------------------------------------------------------------------------
    # Step 2 — S2 regex sweep
    # -------------------------------------------------------------------------
    s2_results: dict[str, str] = {}  # "full" | "partial" | "none"
    for doc, patterns in _S2_COMPILED.items():
        full_matches = [p.search(upper) for p in patterns]
        if any(full_matches):
            # Distinguish a "clean" match: full whitespace pattern vs partial
            # heuristic — if the matched string contains no OCR-noise chars
            matched_text = [m.group(0) for m in full_matches if m]
            clean = any(re.match(r"^[A-Z0-9\s\-/<]+$", mt) for mt in matched_text)
            s2_results[doc] = "full" if clean else "partial"
            sig = f"s2:{doc}_{'full' if clean else 'partial'}_match"
            signals.append(sig)
            raw_scores[doc] += _W2_FULL if clean else _W2_PARTIAL
        else:
            s2_results[doc] = "none"

    # -------------------------------------------------------------------------
    # Step 3 — S1 anchor markers
    # -------------------------------------------------------------------------
    for doc, markers in _S1.items():
        hits = [m for m in markers if m in upper]
        hit_count = min(len(hits), 3)  # cap at 3 per spec
        if hits:
            signals.append(f"s1:{doc}:{hit_count}_markers")
            raw_scores[doc] += _W1 * hit_count

    # S3 structural markers
    for doc, markers in _S3.items():
        hits = [m for m in markers if m in upper]
        hit_count = min(len(hits), 4)  # cap at 4 per spec
        if hits:
            # Extra weight for DL's class-of-vehicle table (unique signal per spec)
            if doc == "driving_licence" and any(m in upper for m in ("CLASS OF VEHICLE", "LMV", "MCWG", "HMV")):
                signals.append(f"s3:{doc}_vehicle_class_table_present")
                raw_scores[doc] += 2  # bonus for highly specific marker
            signals.append(f"s3:{doc}:{hit_count}_markers")
            raw_scores[doc] += _W3 * hit_count

    # -------------------------------------------------------------------------
    # Step 4 — Disqualifier checks
    # -------------------------------------------------------------------------

    # Aadhaar disqualifier: MRZ block present → cannot be Aadhaar
    if _MRZ_LINE_RE.search(upper):
        raw_scores["aadhaar"] = 0.0
        signals.append("disqualifier:aadhaar_mrz_present")

    # PAN disqualifier: Aadhaar grouped number or UIDAI emblem → cannot be PAN
    _AADHAAR_NUM_RE = re.compile(r"\b\d{4}\s\d{4}\s\d{4}\b")
    if _AADHAAR_NUM_RE.search(upper) or "UIDAI" in upper:
        raw_scores["pan"] = 0.0
        signals.append("disqualifier:pan_aadhaar_markers_present")

    # EPIC yellow-flag: EPIC-shaped number without Assembly Constituency text
    if s2_results.get("voter_id") in ("full", "partial") and "ASSEMBLY CONSTITUENCY" not in upper:
        raw_scores["voter_id"] *= 0.6   # recompute per spec (not a full disqualifier)
        signals.append("yellow_flag:voter_id_no_constituency_field")

    # -------------------------------------------------------------------------
    # Step 5 — Normalise and tier
    # -------------------------------------------------------------------------
    normalised: dict[str, float] = {
        doc: round(min(score / _MAX_RAW, 1.0), 3)
        for doc, score in raw_scores.items()
    }

    sorted_types = sorted(normalised.items(), key=lambda x: x[1], reverse=True)
    best_type, best_conf = sorted_types[0]
    second_type, second_conf = sorted_types[1] if len(sorted_types) > 1 else ("unknown", 0.0)

    # Determine tier
    tier: str
    reason_code: str
    ambiguous: list[str] = []
    secondary_review = False

    if best_conf >= _THRESHOLD_MEDIUM and second_conf >= _THRESHOLD_MEDIUM and (best_conf - second_conf) <= _AMBIGUITY_DELTA:
        tier = "ambiguous"
        ambiguous = [best_type, second_type]
        best_type = "unknown"
        reason_code = "multi_type_match"
    elif best_conf < _THRESHOLD_MEDIUM:
        tier = "low"
        best_type = "unknown"
        reason_code = "low_confidence" if not any("mrz_parse_failed" in s for s in signals) else "mrz_parse_failed"
        # Check if OCR quality is the root cause (no S2 matches and very low S1)
        if all(v == "none" for v in s2_results.values()) and best_conf < 0.1:
            reason_code = "ocr_quality_low"
    elif best_conf >= _THRESHOLD_HIGH:
        tier = "high"
        reason_code = "ok"
    else:
        tier = "medium"
        secondary_review = True
        reason_code = "ok"

    return ClassificationResult(
        doc_type=best_type,
        confidence=best_conf,
        tier=tier,
        secondary_review_recommended=secondary_review,
        ambiguous_candidates=ambiguous,
        signals=signals,
        per_type_scores=normalised,
        reason_code=reason_code,
    )


# ---------------------------------------------------------------------------
# Section 3 — Router
# ---------------------------------------------------------------------------

# Edoc variant routing — if provenance source is screenshot, use _EDOC variant
_CHECKLIST_IDS: dict[str, str] = {
    "aadhaar": "CHK_UIDAI_V1",
    "pan": "CHK_NSDL_V1",
    "driving_licence": "CHK_TRANSPORT_V1",
    "voter_id": "CHK_ECI_V1",
    "passport": "CHK_MEA_V1",
    "unknown": "",  # Router refuses to guess
}

_CHECKLIST_EDOC_IDS: dict[str, str] = {
    k: v + "_EDOC" if v else v for k, v in _CHECKLIST_IDS.items()
}


def route_to_checklist(result: ClassificationResult, is_edoc: bool = False) -> str:
    """Strict 1:1 routing lookup.

    Returns the doc_type string on confirmed classification, or "unknown"
    for Low/Ambiguous results.  Never guesses.

    ``is_edoc`` should be True when the provenance stage classified the source
    as a screenshot of an e-document — routes to the _EDOC variant that skips
    physical security-feature checks.
    """
    if result["tier"] in ("low", "ambiguous"):
        return "unknown"
    return result["doc_type"]


# Require an ID pattern, a document-specific heading, and a separate form field.
# Generic words or a number in a caption are insufficient to admit an image.
_ID_HEADINGS = {
    "aadhaar": r"UIDAI|AADHAAR|UNIQUE IDENTIFICATION|आधार|GOVERNMENT OF INDIA",
    "pan": r"INCOME TAX|PERMANENT ACCOUNT NUMBER|आयकर",
    "passport": r"PASSPORT|REPUBLIC OF INDIA",
    "driving_licence": r"DRIVING LICEN[CS]E|TRANSPORT DEPARTMENT|MOTOR VEHICLES",
}
_FIELD_LABEL = re.compile(
    r"\b(?:DOB|D\.O\.B|DATE OF BIRTH|YEAR OF BIRTH|FATHER.?S NAME|"
    r"MALE|FEMALE|NATIONALITY|PLACE OF ISSUE|CLASS OF VEHICLE|VALIDITY)\b",
    re.IGNORECASE,
)


def supports_screening(ocr: dict) -> bool:
    kind = ocr.get("detected_doc_type")
    classification = ocr.get("classification", {})
    if kind not in _ID_HEADINGS or classification.get("doc_type") != kind:
        return False
    if classification.get("tier") not in {"medium", "high"} or ocr.get("confidence", 0) < 0.4:
        return False
    text = ocr.get("normalized_ocr_text", ocr.get("raw_ocr_text", ""))
    signals = classification.get("signals", [])
    if kind == "passport" and "s2:mrz_checksum_valid" in signals:
        return bool(re.search(r"^P<IND", text, re.MULTILINE))
    return bool(
        f"s2:{kind}_full_match" in signals
        and ocr.get("extracted_fields", {}).get("id_number")
        and re.search(r"\b(?:" + _ID_HEADINGS[kind] + r")\b", text, re.IGNORECASE)
        and _FIELD_LABEL.search(text)
    )


def checklist_id(doc_type: str, is_edoc: bool = False) -> str:
    """Return the checklist identifier string for a confirmed doc_type.

    Returns empty string for 'unknown' — callers must handle this as a
    manual-review case, not silently proceed.
    """
    mapping = _CHECKLIST_EDOC_IDS if is_edoc else _CHECKLIST_IDS
    return mapping.get(doc_type, "")
