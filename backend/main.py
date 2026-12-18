"""SIH26188 Document Screening API — FastAPI application.

Routes
------
GET  /api/health                  – liveness check
POST /api/extract                 – Module 1: OCR field extraction
POST /api/analyze-tampering       – Module 3: ELA tamper detection
POST /api/analyze-metadata        – Module 4: EXIF metadata forensics
POST /api/face-match              – Module 5: face match (stub)
POST /api/screen-document         – orchestrator: runs all modules, persists result
GET  /api/cases                   – list all past screenings (descending date)
GET  /api/cases/{case_id}         – full detail for a single screening
"""

from __future__ import annotations

import json
import logging
import os
import math
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Annotated

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware


HOSTED = os.getenv("VERA_HOSTED") == "1" or os.getenv("VERCEL") == "1"
if not HOSTED:
    from sqlalchemy import func
    from .database import Base, SessionLocal, engine
    from .models import ScreeningCase
from .modules.checksum_validator import validate_document_number
from .modules.document_verifier import verify_document
from .modules.face_match import match_faces
from .modules.image_provenance import detect_provenance, ocr_confidence_cap, tamper_weight_modifier
from .modules.metadata_forensics import analyze_metadata
from .modules.document_classifier import supports_screening
from .modules.ocr_extractor import OCRUnavailable, extract_document
from fastapi.responses import JSONResponse
from .modules.tamper_detector import analyze_tampering

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Database bootstrap
# ---------------------------------------------------------------------------

if not HOSTED:
    Base.metadata.create_all(bind=engine)

# ---------------------------------------------------------------------------
# App + CORS
# ---------------------------------------------------------------------------

app = FastAPI(
    title="SIH26188 — Identity Document Screening API",
    description=(
        "Forensic pipeline that screens Aadhaar, PAN, Passport, and Driving "
        "Licence images for signs of tampering or forgery without accessing "
        "any live government database."
    ),
    version="1.0.0",
)

@app.exception_handler(OCRUnavailable)
async def ocr_unavailable(request, exc):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


app.add_middleware(
    CORSMiddleware,
    allow_origins=[] if HOSTED else ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Risk scoring weights (must sum to 100 when all signals fire)
# ---------------------------------------------------------------------------

_WEIGHT_CHECKSUM_FAIL = 40
_WEIGHT_TAMPERING = 35
_WEIGHT_METADATA_FLAG = 15
_WEIGHT_FACE_MISMATCH = 10  # reserved — face match is a stub


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_SCREENING_VERSION = 3
_pdf_lock = Lock()
_ALLOWED_SUFFIXES = {".jpg", ".jpeg", ".png", ".pdf"}


def _pdf_to_image(pdf_path: Path) -> Path:
    """Render the first page of a PDF to a JPEG and return its path.

    Uses pdf2image (poppler-based) if available, falls back to Pillow's PDF
    renderer.  Raises HTTPException(400) if neither can handle the file.
    """
    out = pdf_path.with_suffix(".jpg")
    if HOSTED:
        import pypdfium2 as pdfium
        # PDFium is bundled as a wheel and its native API is not thread-safe.
        with _pdf_lock:
            try:
                with pdfium.PdfDocument(str(pdf_path)) as document:
                    if len(document) != 1:
                        raise HTTPException(422, "Upload a single-page PDF.")
                    page = document[0]
                    width, height = page.get_size()
                    if not all(math.isfinite(v) and v > 0 for v in (width, height)):
                        raise ValueError("Invalid PDF dimensions")
                    bitmap = page.render(scale=min(2.0, 1800 / max(width, height)))
                    try:
                        bitmap.to_pil().convert("RGB").save(out, "JPEG", quality=92)
                    finally:
                        bitmap.close()
                return out
            except HTTPException:
                raise
            except Exception as exc:
                out.unlink(missing_ok=True)
                raise HTTPException(422, "The PDF could not be rendered.") from exc

    # --- attempt 1: pdf2image (best quality, needs poppler) ---
    try:
        from pdf2image import convert_from_path  # type: ignore[import-untyped]
        pages = convert_from_path(str(pdf_path), dpi=200, first_page=1, last_page=1)
        if pages:
            pages[0].convert("RGB").save(out, "JPEG", quality=92)
            logger.info("pdf2image: rendered first page to %s", out)
            return out
    except ImportError:
        logger.info("pdf2image not installed; trying Pillow PDF renderer.")
    except Exception as exc:
        logger.warning("pdf2image failed (%s); trying Pillow fallback.", exc)

    # --- attempt 2: Pillow built-in PDF renderer (requires Pillow>=10 + libtiff) ---
    try:
        from PIL import Image as _Img
        img = _Img.open(str(pdf_path))
        img.seek(0)
        img.convert("RGB").save(out, "JPEG", quality=92)
        logger.info("Pillow PDF renderer: saved first page to %s", out)
        return out
    except Exception as exc:
        logger.warning("Pillow PDF renderer failed (%s).", exc)

    raise HTTPException(
        status_code=400,
        detail=(
            "Could not render the PDF. Install pdf2image + poppler for full PDF support: "
            "pip install pdf2image  (then install poppler-utils on the system)."
        ),
    )


def _save_upload(upload: UploadFile) -> str:
    """Persist the upload to a temp file ready for OCR.

    For PDFs: renders the first page to JPEG using _pdf_to_image.
    For images: validates the image and preserves the uploaded bytes.
    """
    if HOSTED and upload.size is not None and upload.size > 4 * 1024 * 1024:
        raise HTTPException(413, "Upload a file of 4 MiB or less.")
    suffix = Path(upload.filename or "document.jpg").suffix.lower()
    if suffix not in _ALLOWED_SUFFIXES:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type {suffix!r}. Accepted: JPEG, PNG, PDF.",
        )

    tmp = Path(tempfile.gettempdir()) / f"sih26188-{uuid.uuid4()}{suffix}"
    with tmp.open("wb") as fh:
        shutil.copyfileobj(upload.file, fh)
    logger.info("Saved raw upload to %s (%d bytes)", tmp, tmp.stat().st_size)

    # PDF path — convert first page to JPEG, delete the raw PDF
    if suffix == ".pdf":
        try:
            img_path = _pdf_to_image(tmp)
        finally:
            tmp.unlink(missing_ok=True)
        logger.info("PDF converted to image: %s", img_path)
        return str(img_path)

    # Preserve the original compression and EXIF for the forensic checks.
    from PIL import Image
    try:
        with Image.open(tmp) as image:
            if image.format not in {"JPEG", "PNG"}:
                raise ValueError("Unsupported image data")
            if HOSTED and (image.width * image.height > 8_000_000 or max(image.size) > 8192):
                raise HTTPException(413, "Resize the image to 8 megapixels or less and at most 8192 pixels per side.")
            image.verify()
        with Image.open(tmp) as image:
            image.load()  # Some JPEG decoders detect truncated pixels only during decoding.
    except HTTPException:
        tmp.unlink(missing_ok=True)
        raise
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        raise HTTPException(422, "Flagged upload: provide a readable JPEG, PNG or PDF document.") from exc
    return str(tmp)



def _compute_risk_score(
    doc_type: str,
    checksum: dict,
    tampering: dict,
    metadata: dict,
    tamper_weight: float = 1.0,
) -> tuple[int, str]:
    """Combine module outputs into a single 0-100 risk score.

    tamper_weight (0.0–1.0) is supplied by the provenance module to
    downgrade ELA/tamper contribution when the image source makes ELA
    unreliable (e.g. heavily compressed WhatsApp forwards).
    """
    score = 0

    # Checksum failure — only meaningful when the doc type was actually identified
    if doc_type != "unknown" and not checksum.get("checksum_valid", True):
        score += _WEIGHT_CHECKSUM_FAIL

    # ELA tamper signal — weighted by provenance confidence
    if tampering.get("suspicious_regions_detected"):
        score += int(_WEIGHT_TAMPERING * tamper_weight)

    # Metadata red flags — editing software OR timestamp anomaly
    if metadata.get("editing_software_detected") or metadata.get("timestamp_anomaly"):
        score += _WEIGHT_METADATA_FLAG

    score = min(score, 100)  # cap at 100

    if score > 60:
        level = "HIGH"
    elif score >= 30:
        level = "MEDIUM"
    else:
        level = "LOW"

    return score, level


def _run_screening(image_path: str) -> dict:
    """Execute the full forensic pipeline and return aggregated results."""

    ocr = extract_document(image_path)
    if ocr.get("classification", {}).get("tier") == "ambiguous":
        raise HTTPException(422, "Flagged upload: conflicting document types. Submit one clearly readable ID at a time.")
    if not supports_screening(ocr):
        raise HTTPException(
            422, "Flagged upload: no supported identity document could be recognized with enough confidence. "
            "Upload a clear Aadhaar card, PAN card, Indian passport or driving licence with readable ID details."
        )

    # Stage 0 — Provenance detection (runs before OCR so preprocessing is informed)
    provenance = detect_provenance(image_path)
    tw = tamper_weight_modifier(provenance)
    ocr_cap = ocr_confidence_cap(provenance)

    # Module 1 — OCR (provenance-aware preprocessing applied inside extract_document)
    doc_type: str = ocr["detected_doc_type"]
    fields: dict = ocr["extracted_fields"]

    # Cap OCR confidence based on provenance degradation
    raw_ocr_confidence: float = ocr.get("confidence", 0.0)
    effective_confidence = round(min(raw_ocr_confidence, ocr_cap), 3)
    ocr = {**ocr, "confidence": effective_confidence, "raw_confidence": raw_ocr_confidence}

    # Module 2 — Checksum / format validation
    checksum = validate_document_number(
        doc_type,
        fields.get("id_number"),
        fields.get("mrz_lines"),
    )

    # Module 3 — ELA tamper detection
    tampering = analyze_tampering(image_path)

    # Module 4 — Metadata forensics
    metadata = analyze_metadata(image_path)

    # Module 5 — Document-specific verification
    verification = verify_document(
        doc_type=doc_type,
        extracted_fields=fields,
        ocr_text=ocr["normalized_ocr_text"],
        tampering=tampering,
        metadata=metadata,
    )

    # Aggregate risk score (tamper contribution downweighted by provenance)
    score, level = _compute_risk_score(doc_type, checksum, tampering, metadata, tamper_weight=tw)

    review_reasons = list(verification["red_flags"])
    if not checksum.get("checksum_valid"):
        review_reasons.append("The document number or check digits could not be validated.")
    if effective_confidence < 0.5:
        review_reasons.append("Text recognition confidence is limited.")
    if any(label in ocr["raw_ocr_text"].upper() for label in ("SYNTHETIC", "SPECIMEN", "NOT VALID")):
        review_reasons.append("The document contains a sample or specimen marking.")
    if review_reasons and level == "LOW":
        score, level = 30, "MEDIUM"

    return {
        "overall_risk_score": score,
        "risk_level": level,
        "provenance": {
            "source": provenance["provenance_source"],
            "confidence": provenance["confidence"],
            "multi_generation_compression": provenance["multi_generation_compression"],
            "signals": provenance["signals"],
            "tamper_weight_applied": round(tw, 2),
            "ocr_confidence_cap_applied": round(ocr_cap, 2),
            "note": provenance["note"],
        },
        "doc_type_classification": ocr.get("classification", {}),
        "verification": verification,
        "module_results": {
            "screening_version": _SCREENING_VERSION,
            "review_reasons": review_reasons,
            "ocr": ocr,
            "checksum": checksum,
            "tampering": tampering,
            "metadata": metadata,
        },
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

@app.get("/api/health", tags=["infrastructure"])
def health() -> dict:
    """Liveness check."""
    return {"status": "ok", "service": "SIH26188 document screening", "version": "1.0.0"}


@app.post("/api/extract", tags=["modules"])
def extract(file: Annotated[UploadFile, File(description="JPEG or PNG document image")]):
    """Module 1 — OCR field extraction."""
    path = _save_upload(file)
    try:
        return extract_document(path)
    finally:
        Path(path).unlink(missing_ok=True)


@app.post("/api/analyze-tampering", tags=["modules"])
def tampering_endpoint(file: Annotated[UploadFile, File(description="JPEG or PNG document image")]):
    """Module 3 — ELA tamper detection."""
    path = _save_upload(file)
    try:
        return analyze_tampering(path)
    finally:
        Path(path).unlink(missing_ok=True)


@app.post("/api/analyze-metadata", tags=["modules"])
def metadata_endpoint(file: Annotated[UploadFile, File(description="JPEG or PNG document image")]):
    """Module 4 — EXIF metadata forensics."""
    path = _save_upload(file)
    try:
        return analyze_metadata(path)
    finally:
        Path(path).unlink(missing_ok=True)


@app.post("/api/face-match", tags=["modules"])
async def face_match_endpoint(
    document: Annotated[UploadFile, File(description="Document image")],
    selfie: Annotated[UploadFile, File(description="Live selfie image")],
):
    """Module 5 — Face match (stub; returns not-implemented response)."""
    if HOSTED:
        raise HTTPException(501, "Face matching is unavailable.")
    doc_path = _save_upload(document)
    selfie_path = _save_upload(selfie)
    try:
        return match_faces(doc_path, selfie_path)
    finally:
        Path(doc_path).unlink(missing_ok=True)
        Path(selfie_path).unlink(missing_ok=True)


@app.post("/api/screen-document", tags=["screening"])
def screen_document(file: Annotated[UploadFile, File(description="JPEG or PNG document image")]):
    """Orchestrator — run all modules, score, persist, and return full result."""
    path = _save_upload(file)
    try:
        result = _run_screening(path)
    finally:
        Path(path).unlink(missing_ok=True)

    case_id = str(uuid.uuid4())
    timestamp = datetime.now(timezone.utc).isoformat()
    result.update({"case_id": case_id, "timestamp": timestamp})

    if HOSTED:
        return result

    with SessionLocal() as session:
        session.add(
            ScreeningCase(
                case_id=case_id,
                document_type=result["module_results"]["ocr"]["detected_doc_type"],
                risk_score=result["overall_risk_score"],
                risk_level=result["risk_level"],
                module_results=json.dumps(result["module_results"]),
            )
        )
        session.commit()

    logger.info(
        "Screening complete — case_id=%s doc_type=%s risk=%s/%s",
        case_id,
        result["module_results"]["ocr"]["detected_doc_type"],
        result["overall_risk_score"],
        result["risk_level"],
    )
    return result


@app.get("/api/cases", tags=["history"])
def list_cases() -> list[dict]:
    """Return all past screenings in descending chronological order."""
    if HOSTED:
        raise HTTPException(404, "Hosted case summaries are kept in the browser tab.")
    with SessionLocal() as session:
        rows = (
            session.query(ScreeningCase.case_id, ScreeningCase.document_type, ScreeningCase.created_at,
                          ScreeningCase.risk_level, ScreeningCase.risk_score,
                          func.json_extract(ScreeningCase.module_results, "$.screening_version").label("version"))
            .order_by(ScreeningCase.created_at.desc())
            .all()
        )
        return [
            {
                "case_id": row.case_id,
                "document_type": row.document_type,
                "risk_score": row.risk_score if row.version == _SCREENING_VERSION else None,
                "risk_level": row.risk_level if row.version == _SCREENING_VERSION else "RESCREEN",
                "timestamp": row.created_at.isoformat(),
            }
            for row in rows
        ]


@app.get("/api/cases/{case_id}", tags=["history"])
def get_case(case_id: str) -> dict:
    """Return full detail for a single screening case."""
    if HOSTED:
        raise HTTPException(404, "Hosted case summaries are kept in the browser tab.")
    with SessionLocal() as session:
        row = session.get(ScreeningCase, case_id)
        if row is None:
            raise HTTPException(status_code=404, detail=f"Case {case_id!r} not found.")
        modules = json.loads(row.module_results)
        current = modules.get("screening_version") == _SCREENING_VERSION
        return {
            "case_id": row.case_id,
            "document_type": row.document_type,
            "overall_risk_score": row.risk_score if current else None,
            "risk_level": row.risk_level if current else "RESCREEN",
            "timestamp": row.created_at.isoformat(),
            "module_results": modules if current else {},
        }
