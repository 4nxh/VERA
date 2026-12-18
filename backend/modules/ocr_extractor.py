"""Best-effort OCR and document-type/field extraction.

Primary engine: EasyOCR (GPU disabled for portability).
Fallback engine: pytesseract (must be installed separately on Windows).

The reader is cached at module level so repeated calls in a single server
process pay the initialisation cost only once.
"""

from __future__ import annotations

from datetime import datetime
from functools import lru_cache
from threading import Lock

import os
import logging
import re
import tempfile
import uuid
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Image preprocessing — upscale + sharpen for better OCR accuracy
# ---------------------------------------------------------------------------

def _preprocess_for_ocr(image_path: str) -> str:
    """Return path to a preprocessed copy of the image optimised for OCR.

    Delegates to the provenance-aware preprocessor when available; falls back
    to a simple upscale+sharpen if the provenance module is unavailable.
    """
    try:
        from .image_provenance import detect_provenance, preprocess_for_provenance
        provenance = detect_provenance(image_path)
        logger.info("Provenance: source=%s confidence=%.2f multi_gen=%s",
                    provenance["provenance_source"], provenance["confidence"],
                    provenance["multi_generation_compression"])
        return preprocess_for_provenance(image_path, provenance)
    except Exception as exc:
        logger.warning("Provenance preprocessing unavailable (%s); using fallback", exc)

    # Fallback: basic upscale + sharpen
    try:
        from PIL import Image, ImageEnhance, ImageFilter

        img = Image.open(image_path).convert("RGB")

        min_width = 1400
        if img.width < min_width:
            scale = min_width / img.width
            new_size = (int(img.width * scale), int(img.height * scale))
            img = img.resize(new_size, Image.Resampling.LANCZOS)

        img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
        img = ImageEnhance.Contrast(img).enhance(1.3)

        suffix = Path(image_path).suffix or ".jpg"
        tmp = Path(tempfile.gettempdir()) / f"vera-ocr-pre-{uuid.uuid4()}{suffix}"
        img.save(tmp, quality=95)
        return str(tmp)
    except Exception as exc:
        logger.warning("Fallback preprocessing failed (%s); using original.", exc)
        return image_path


# ---------------------------------------------------------------------------
# OCR engine — lazy singleton
# ---------------------------------------------------------------------------

_reader_cache: Any = None


def _get_reader() -> Any:
    """Return a cached EasyOCR Reader (English only), or None if unavailable.

    English-only is used because the Hindi model is not guaranteed to be
    pre-downloaded and EasyOCR silently downloads missing models on first use,
    which would block the request thread for minutes.  The English model is
    already installed as part of the standard easyocr package.

    The reader is pre-warmed at module import time (see bottom of file) so the
    first HTTP request is never the one paying the initialisation cost.
    """
    global _reader_cache
    if _reader_cache is not None:
        return _reader_cache
    try:
        import easyocr  # type: ignore[import-untyped]
        _reader_cache = easyocr.Reader(["en"], gpu=False, verbose=False)
        logger.info("EasyOCR reader initialised (en).")
        return _reader_cache
    except Exception as exc:
        logger.warning("EasyOCR unavailable (%s); will fall back to pytesseract.", exc)
        return None
    except Exception as exc:
        logger.warning("EasyOCR unavailable (%s); will fall back to pytesseract.", exc)
        return None


def _ocr_easyocr(image_path: str) -> tuple[str, float]:
    reader = _get_reader()
    if reader is None:
        return "", 0.0
    preprocessed = _preprocess_for_ocr(image_path)
    cleanup = preprocessed != image_path  # only delete if we created a new file
    try:
        rows = reader.readtext(preprocessed, detail=1, paragraph=False)
    except Exception as exc:
        logger.warning("EasyOCR readtext failed: %s", exc)
        return "", 0.0
    finally:
        if cleanup:
            try:
                Path(preprocessed).unlink(missing_ok=True)
            except Exception:
                pass
    if not rows:
        return "", 0.0
    text = "\n".join(str(row[1]) for row in rows)
    confidence = sum(float(row[2]) for row in rows) / len(rows)
    return text, round(confidence, 3)


def _ocr_pytesseract(image_path: str) -> tuple[str, float]:
    try:
        import pytesseract  # type: ignore[import-untyped]
        from PIL import Image
        preprocessed = _preprocess_for_ocr(image_path)
        cleanup = preprocessed != image_path
        try:
            # oem 3 = default LSTM, psm 6 = uniform block of text
            config = "--oem 3 --psm 6"
            text = pytesseract.image_to_string(Image.open(preprocessed), config=config)
        finally:
            if cleanup:
                try:
                    Path(preprocessed).unlink(missing_ok=True)
                except Exception:
                    pass
        return text, 0.45 if text.strip() else 0.0
    except Exception as exc:
        logger.warning("pytesseract failed: %s", exc)
        return "", 0.0


class OCRUnavailable(RuntimeError):
    pass


@lru_cache(maxsize=1)
def _local_reader():
    if os.getenv("VERA_HOSTED") == "1" or os.getenv("VERCEL") == "1":
        from rapidocr import RapidOCR
        return RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": 2,
                                "EngineConfig.onnxruntime.inter_op_num_threads": 1})
    from rapidocr_onnxruntime import RapidOCR
    return RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1)


_reader_lock = Lock()


def extract_text(image_path: str) -> tuple[str, float]:
    """Use the packaged local reader, preserving older optional OCR backends."""
    try:
        with _reader_lock:
            output = _local_reader()(image_path)
            if hasattr(output, "txts"):
                if not output.txts:
                    return "", 0.0
                return "\n".join(output.txts), sum(output.scores) / len(output.scores)
            rows, _ = output
        if not rows:
            return "", 0.0
        return "\n".join(row[1] for row in rows), sum(row[2] for row in rows) / len(rows)
    except Exception as exc:
        logger.warning("Packaged OCR failed: %s", exc)
        for engine in (_ocr_easyocr, _ocr_pytesseract):
            text, confidence = engine(image_path)
            if text.strip():
                return text, confidence
        raise OCRUnavailable("Text recognition is unavailable. Please retry later.") from exc


# ---------------------------------------------------------------------------
# Document-type detection — delegates to the scored classifier
# ---------------------------------------------------------------------------

def detect_type(text: str) -> str:
    """Return the doc_type string from the scored classifier.

    This is a thin shim kept for backwards compatibility.  Callers that need
    the full ClassificationResult (confidence, tier, signals, per-type scores)
    should call document_classifier.classify_document_type() directly.
    """
    try:
        from .document_classifier import classify_document_type, route_to_checklist
        result = classify_document_type(text)
        return route_to_checklist(result)
    except Exception as exc:
        logger.warning("Scored classifier failed (%s); falling back to legacy heuristic", exc)
        return _detect_type_legacy(text)


def _detect_type_legacy(text: str) -> str:
    """Legacy keyword heuristic — fallback only, do not call directly."""
    _AADHAAR_KEYWORDS = {"AADHAAR", "UIDAI", "UNIQUE IDENTIFICATION", "\u0906\u0927\u093e\u0930"}
    _PAN_KEYWORDS = {"INCOME TAX", "PERMANENT ACCOUNT", "INCOME TAX DEPARTMENT"}
    _PASSPORT_KEYWORDS = {"REPUBLIC OF INDIA", "MINISTRY OF EXTERNAL", "PASSPORT NO"}
    _DL_KEYWORDS = {"DRIVING LICENCE", "DRIVING LICENSE", "MOTOR VEHICLES", "TRANSPORT DEPARTMENT"}
    _MRZ_LINE_RE_LEG = re.compile(r"^[A-Z0-9<]{30,44}$", re.MULTILINE)
    upper = text.upper()
    if any(kw in upper for kw in _PAN_KEYWORDS) or _PAN_RE.search(upper):
        if not any(kw in upper for kw in _AADHAAR_KEYWORDS):
            return "pan"
    if _MRZ_LINE_RE_LEG.search(upper) or any(kw in upper for kw in _PASSPORT_KEYWORDS):
        return "passport"
    if any(kw in upper for kw in _DL_KEYWORDS):
        return "driving_licence"
    if any(kw in upper for kw in _AADHAAR_KEYWORDS) or _AADHAAR_NUM_RE.search(text):
        return "aadhaar"
    if _PAN_RE.search(upper):
        return "pan"
    if _AADHAAR_NUM_RE.search(text):
        return "aadhaar"
    return "unknown"


# ---------------------------------------------------------------------------
# Shared regex patterns
# ---------------------------------------------------------------------------

_DOB_LABELLED_RE = re.compile(
    r"(?:DOB|D\.O\.B\.?|DATE\s+OF\s+BIRTH|BIRTH\s+DATE)\s*[:\-]?\s*"
    r"([0-9]{1,2}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4})",
    re.IGNORECASE,
)
_NAME_LABEL_RE = re.compile(r"(?:^|\n)\s*NAME\s*[:\-]\s*(.+)", re.IGNORECASE)
_FATHER_RE = re.compile(
    r"(?:FATHER(?:'?S)?\s+NAME|S/O|D/O|W/O)\s*[:\-]?\s*(.+)", re.IGNORECASE
)
_GENDER_RE = re.compile(r"\b(MALE|FEMALE|TRANSGENDER)\b", re.IGNORECASE)
_ADDRESS_RE = re.compile(
    r"ADDRESS\s*[:\-]\s*(.+(?:\n.+){0,4})", re.IGNORECASE
)
_NATIONALITY_RE = re.compile(r"NATIONALITY\s*[:\-]?\s*([A-Z]+)", re.IGNORECASE)
_ISSUE_DATE_RE = re.compile(
    r"(?:DATE\s+OF\s+ISSUE|ISSUE\s+DATE|DATE\s+OF\s+ISSUANCE|ISSUED\s+ON)\s*[:\-]?\s*"
    r"([0-9]{1,2}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4})",
    re.IGNORECASE,
)
_EXPIRY_RE = re.compile(
    r"(?:DATE\s+OF\s+EXPIRY|EXPIRY\s+DATE?|VALID\s+(?:UPTO|TILL|UNTIL)|EXPIRES?)\s*[:\-]?\s*"
    r"([0-9]{1,2}[/\-.][0-9]{1,2}[/\-.][0-9]{2,4})",
    re.IGNORECASE,
)
_VID_RE = re.compile(r"\b[0-9]{4}(?:[ -]?[0-9]{4}){3}\b")
_AADHAAR_NUM_RE = re.compile(r"\b\d{4}[ -]+\d{4}[ -]+\d{4}\b|\b\d{12}\b")
_PAN_RE = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
_DL_NUM_RE = re.compile(r"\b([A-Z]{2}[ -]?\d{2}[ -]?\d{4}[ -]?\d{7})\b")
_PASSPORT_NUM_RE = re.compile(r"\b([A-Z][0-9]{7})\b")
_MRZ_CANDIDATE_RE = re.compile(r"^[A-Z0-9<]{30,44}$")


# ---------------------------------------------------------------------------
# Utility helpers
# ---------------------------------------------------------------------------

def _find_dob(text: str) -> str | None:
    m = _DOB_LABELLED_RE.search(text)
    if not m:
        return None
    value = m.group(1)
    normalized = re.sub(r"[.-]", "/", value)
    year = normalized.rsplit("/", 1)[-1]
    try:
        datetime.strptime(normalized, "%d/%m/%Y" if len(year) == 4 else "%d/%m/%y")
    except ValueError:
        return None
    return value


def _find_name_label(text: str) -> str | None:
    m = _NAME_LABEL_RE.search(text)
    return m.group(1).strip() if m else None


def _find_name_heuristic(lines: list[str]) -> str | None:
    """Look for a capitalised two-word (or more) line that looks like a name."""
    skip_keywords = {
        "AADHAAR", "INDIA", "GOVERNMENT", "UNIQUE", "UIDAI",
        "INCOME", "TAX", "PERMANENT", "ACCOUNT", "DRIVING",
        "LICENCE", "LICENSE", "PASSPORT", "REPUBLIC", "MINISTRY",
        "DEPARTMENT", "AUTHORITY", "SAMPLE", "SYNTHETIC",
    }
    for line in lines:
        words = line.strip().split()
        if len(words) < 2 or len(words) > 6:
            continue
        if not all(w.isalpha() for w in words):
            continue
        if any(w.upper() in skip_keywords for w in words):
            continue
        # Title-cased or all-caps — both are plausible for scanned IDs
        if line.istitle() or line.isupper():
            return line.strip()
    return None


def _find_aadhaar_name(text: str, lines: list[str]) -> str | None:
    """Positional heuristic for Aadhaar name extraction.

    On a real Aadhaar card the layout is typically:
        Government of India
        <Holder Name>          <- this is what we want
        DOB: DD/MM/YYYY
        Male / Female
        <Aadhaar number>

    Strategy:
    1. Find the line that contains a DOB pattern or MALE/FEMALE keyword.
    2. Return the closest non-empty line above it that looks like a name
       (alpha chars only, 2-5 words, not a keyword/header line).
    3. Fall back to the generic heuristic.
    """
    skip_keywords = {
        "AADHAAR", "INDIA", "GOVERNMENT", "UNIQUE", "UIDAI",
        "INCOME", "TAX", "PERMANENT", "ACCOUNT", "DRIVING",
        "LICENCE", "LICENSE", "PASSPORT", "REPUBLIC", "MINISTRY",
        "DEPARTMENT", "AUTHORITY", "SAMPLE", "SYNTHETIC",
        "MALE", "FEMALE", "TRANSGENDER", "DOB", "DATE", "BIRTH",
        "ENROLMENT", "VID", "ADDRESS", "DOWNLOAD",
    }

    dob_re = re.compile(r"\b\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}\b")
    gender_re = re.compile(r"\b(MALE|FEMALE|TRANSGENDER)\b", re.IGNORECASE)

    anchor_idx = None
    for i, line in enumerate(lines):
        if dob_re.search(line) or gender_re.search(line):
            anchor_idx = i
            break

    if anchor_idx is not None and anchor_idx > 0:
        # Walk backwards from the anchor to find a plausible name line
        for j in range(anchor_idx - 1, -1, -1):
            candidate = lines[j].strip()
            words = candidate.split()
            if len(words) < 2 or len(words) > 6:
                continue
            # Must be all-alpha words
            if not all(w.isalpha() for w in words):
                continue
            if any(w.upper() in skip_keywords for w in words):
                continue
            # Accept title-case, ALL-CAPS, or mixed case (some cards use mixed)
            return candidate

    # Fall back to generic heuristic
    return _find_name_heuristic(lines)


# ---------------------------------------------------------------------------
# Per-document field extractors
# ---------------------------------------------------------------------------

def _extract_aadhaar_fields(text: str, lines: list[str]) -> dict[str, Any]:
    fields: dict[str, Any] = {}

    m = _AADHAAR_NUM_RE.search(_VID_RE.sub(" ", text))
    if m:
        fields["id_number"] = re.sub(r"[\s-]", "", m.group(0))

    dob = _find_dob(text)
    if dob:
        fields["dob"] = dob

    mg = _GENDER_RE.search(text)
    if mg:
        fields["gender"] = mg.group(1).upper()

    name = _find_name_label(text) or _find_aadhaar_name(text, lines)
    if name:
        fields["name"] = name

    ma = _ADDRESS_RE.search(text)
    if ma:
        fields["address"] = re.sub(r"\s+", " ", ma.group(1)).strip()

    return fields


def _extract_pan_fields(text: str, lines: list[str]) -> dict[str, Any]:
    fields: dict[str, Any] = {}

    m = _PAN_RE.search(text.upper())
    if m:
        fields["id_number"] = m.group(0).strip()

    dob = _find_dob(text)
    if dob:
        fields["dob"] = dob

    name = _find_name_label(text) or _find_name_heuristic(lines)
    if name:
        fields["name"] = name

    mf = _FATHER_RE.search(text)
    if mf:
        fields["father_name"] = mf.group(1).strip()

    return fields


def _extract_passport_fields(text: str, lines: list[str]) -> dict[str, Any]:
    fields: dict[str, Any] = {}

    printed = "\n".join(line for line in lines if not _MRZ_CANDIDATE_RE.fullmatch(line.strip().upper()))
    mp = _PASSPORT_NUM_RE.search(printed.upper())
    if mp:
        fields["id_number"] = mp.group(1)

    dob = _find_dob(text)
    if dob:
        fields["dob"] = dob

    mn = _NATIONALITY_RE.search(text)
    if mn:
        fields["nationality"] = mn.group(1).upper()

    mi = _ISSUE_DATE_RE.search(text)
    if mi:
        fields["issue_date"] = mi.group(1).strip()

    me = _EXPIRY_RE.search(text)
    if me:
        fields["expiry_date"] = me.group(1).strip()

    # MRZ extraction — last two lines matching the MRZ pattern
    mrz_lines = [
        ln.strip().upper()
        for ln in lines
        if _MRZ_CANDIDATE_RE.fullmatch(ln.strip().upper())
    ]
    if mrz_lines:
        fields["mrz_lines"] = mrz_lines[-2:]
        # Parse name from MRZ line 0 (positions 5-43 contain SURNAME<<GIVEN)
        line0 = mrz_lines[-2] if len(mrz_lines) >= 2 else mrz_lines[-1]
        if len(line0) >= 44:
            name_field = line0[5:44]
            parts = name_field.split("<<")
            if len(parts) >= 2:
                surname = parts[0].replace("<", " ").strip()
                given = parts[1].replace("<", " ").strip()
                if given or surname:
                    fields.setdefault("name", f"{given} {surname}".strip())

    # Prefer explicit NAME label if present
    label_name = _find_name_label(text)
    if label_name:
        fields["name"] = label_name
    elif "name" not in fields:
        name = _find_name_heuristic(lines)
        if name:
            fields["name"] = name

    return fields


def _extract_dl_fields(text: str, lines: list[str]) -> dict[str, Any]:
    fields: dict[str, Any] = {}

    m = _DL_NUM_RE.search(text.upper())
    if m:
        fields["id_number"] = m.group(1)

    dob = _find_dob(text)
    if dob:
        fields["dob"] = dob

    name = _find_name_label(text) or _find_name_heuristic(lines)
    if name:
        fields["name"] = name

    mi = _ISSUE_DATE_RE.search(text)
    if mi:
        fields["issue_date"] = mi.group(1).strip()

    me = _EXPIRY_RE.search(text)
    if me:
        fields["expiry_date"] = me.group(1).strip()

    ma = _ADDRESS_RE.search(text)
    if ma:
        fields["address"] = re.sub(r"\s+", " ", ma.group(1)).strip()

    return fields


def _extract_unknown_fields(text: str) -> dict[str, Any]:
    """Best-effort extraction when document type is unknown."""
    fields: dict[str, Any] = {}
    m = _AADHAAR_NUM_RE.search(_VID_RE.sub(" ", text))
    if m:
        fields["id_number"] = re.sub(r"[\s-]", "", m.group(0))
    m2 = _PAN_RE.search(text.upper())
    if m2:
        fields["id_number"] = m2.group(0)
    dob = _find_dob(text)
    if dob:
        fields["dob"] = dob
    return fields


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def extract_fields(text: str, doc_type: str) -> dict[str, Any]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    if doc_type == "aadhaar":
        return _extract_aadhaar_fields(text, lines)
    if doc_type == "pan":
        return _extract_pan_fields(text, lines)
    if doc_type == "passport":
        return _extract_passport_fields(text, lines)
    if doc_type == "driving_licence":
        return _extract_dl_fields(text, lines)
    return _extract_unknown_fields(text)


# OCR often joins words within a printed field. Restore only known labels.
_PRINTED_LABELS = (
    "Government of India", "Income Tax Department", "Permanent Account Number Card",
    "Permanent Account Number", "Unique Identification Authority", "Republic of India",
    "Driving Licence", "Driving License", "Transport Department", "Year of Birth",
    "Date of Birth", "Place of Issue", "Class of Vehicle", "Father's Name",
)
_LABEL_PATTERNS = [
    (re.compile(r"\b" + r"[ \t]*".join(map(re.escape, label.split())) + r"\b", re.I), label)
    for label in _PRINTED_LABELS
]


def extract_document(image_path: str) -> dict[str, Any]:
    """Run OCR on *image_path* and return structured document data.

    Returns a dict with keys: detected_doc_type, extracted_fields,
    raw_ocr_text, confidence, classification (full ClassificationResult).
    """
    raw_text, confidence = extract_text(image_path)
    text = raw_text
    for pattern, label in _LABEL_PATTERNS:
        text = pattern.sub(label, text)

    # Run the scored classifier for full result including tier/signals
    classification: dict[str, Any] = {}
    doc_type = "unknown"
    try:
        from .document_classifier import classify_document_type, route_to_checklist
        cls_result = classify_document_type(text)
        doc_type = route_to_checklist(cls_result)
        classification = dict(cls_result)
    except Exception as exc:
        logger.warning("Classifier failed (%s); using legacy heuristic", exc)
        doc_type = _detect_type_legacy(text)

    return {
        "detected_doc_type": doc_type,
        "extracted_fields": extract_fields(text, doc_type),
        "raw_ocr_text": raw_text,
        "normalized_ocr_text": text,
        "confidence": confidence,
        "classification": classification,
    }
