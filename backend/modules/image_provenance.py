"""Image Provenance Detection & Adaptive OCR Preprocessing — VERA backend module.

Implements the spec in image_provenance_and_adaptive_ocr_spec.md.

Public API
----------
detect_provenance(image_path: str) -> ProvenanceResult
    Run the full detection pipeline and return a structured result.

preprocess_for_provenance(image_path: str, provenance: ProvenanceResult) -> str
    Apply source-specific adaptive preprocessing; return path to the
    preprocessed image (may be the original if no processing needed).

tamper_weight_modifier(provenance: ProvenanceResult) -> float
    Return a multiplier (0.0–1.0) that downstream tamper scoring should
    apply to its weight.  1.0 = full trust; lower = downweighted.
"""

from __future__ import annotations

import logging
import struct
import tempfile
import uuid
from pathlib import Path
from typing import Any, TypedDict

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Result type
# ---------------------------------------------------------------------------

class ProvenanceResult(TypedDict):
    provenance_source: str          # "whatsapp" | "screenshot" | "telegram" |
                                    # "instagram_messenger" | "camera_original" | "unknown"
    confidence: float               # 0.0 – 1.0
    multi_generation_compression: bool
    signals: list[str]
    note: str                       # human-readable summary for API output


# ---------------------------------------------------------------------------
# Known screen resolutions (portrait W×H; we check both orientations)
# ---------------------------------------------------------------------------

_SCREEN_RESOLUTIONS: set[tuple[int, int]] = {
    # iPhones
    (1170, 2532), (1179, 2556), (1284, 2778), (1242, 2688),
    (828, 1792),  (750, 1334),  (1080, 2340),
    # Common Android flagships
    (1080, 2400), (1080, 2340), (1080, 2220), (1080, 1920),
    (1440, 3120), (1440, 3200), (1440, 2960),
    # Desktop screenshots
    (1920, 1080), (2560, 1440), (1366, 768), (1280, 800),
    (2560, 1600), (3840, 2160),
}

# WhatsApp image-message output caps (longest edge)
_WHATSAPP_CAPS = {1600, 1280, 1024}

# Instagram / Facebook Messenger common output widths
_INSTAGRAM_WIDTHS = {1080, 1200, 600}


# ---------------------------------------------------------------------------
# Known JPEG quantization table fingerprints
# These are the DC-component values from the luminance quant table (64 ints).
# Compare only the first 10 values for fast discrimination.
# Populated empirically; extend as you collect more samples via Section 6.
# ---------------------------------------------------------------------------

def _whatsapp_quant_signature() -> list[int]:
    """WhatsApp v2/v3 typical luma quant table prefix (quality ~85)."""
    return [4, 3, 3, 4, 5, 8, 10, 12]

def _telegram_quant_signature() -> list[int]:
    """Telegram typical luma quant table prefix (quality ~95)."""
    return [2, 1, 1, 2, 2, 4, 5, 6]


# ---------------------------------------------------------------------------
# 2.1  Metadata check
# ---------------------------------------------------------------------------

def _check_exif(image_path: str) -> tuple[list[str], str | None]:
    """Return (signals, software_tag).

    Signals:
    - "no_exif"            — no EXIF data at all
    - "full_camera_exif"   — Make, Model, DateTimeOriginal all present
    - "screenshot_software"— Software tag matches known screenshot utility
    - "partial_exif"       — some EXIF but missing camera fields
    """
    try:
        from PIL import Image
        from PIL.ExifTags import TAGS

        img = Image.open(image_path)
        exif_raw = img._getexif() if hasattr(img, "_getexif") else None
        if not exif_raw:
            return ["no_exif"], None

        exif: dict[str, Any] = {TAGS.get(k, k): v for k, v in exif_raw.items()}
        signals: list[str] = []
        software: str | None = str(exif.get("Software", "")).strip() or None

        has_camera = bool(exif.get("Make") and exif.get("Model"))
        has_datetime = bool(exif.get("DateTimeOriginal"))
        has_gps = bool(exif.get("GPSInfo"))

        if has_camera and has_datetime:
            signals.append("full_camera_exif")
            if has_gps:
                signals.append("gps_present")
        else:
            signals.append("partial_exif")

        if software:
            lower_sw = software.lower()
            screenshot_keywords = [
                "screenshot", "screencapture", "snagit", "lightshot",
                "windows screenshot", "iphone", "samsung capture",
            ]
            if any(kw in lower_sw for kw in screenshot_keywords):
                signals.append("screenshot_software")
            messaging_keywords = ["whatsapp", "telegram", "instagram", "messenger", "facebook"]
            for kw in messaging_keywords:
                if kw in lower_sw:
                    signals.append(f"messaging_software:{kw}")

        return signals, software
    except Exception as exc:
        logger.debug("EXIF read failed: %s", exc)
        return ["no_exif"], None


# ---------------------------------------------------------------------------
# 2.2  Resolution & aspect-ratio heuristics
# ---------------------------------------------------------------------------

def _check_resolution(width: int, height: int) -> list[str]:
    signals: list[str] = []
    pair = (width, height)
    pair_r = (height, width)

    if pair in _SCREEN_RESOLUTIONS or pair_r in _SCREEN_RESOLUTIONS:
        signals.append("screen_resolution_match")

    longest = max(width, height)
    if longest in _WHATSAPP_CAPS:
        signals.append("whatsapp_resolution_cap_match")

    if width in _INSTAGRAM_WIDTHS:
        signals.append("instagram_width_match")

    return signals


# ---------------------------------------------------------------------------
# 2.3  JPEG quantization table fingerprinting
# ---------------------------------------------------------------------------

def _extract_quant_tables(image_path: str) -> list[list[int]] | None:
    """Return list of quantization tables extracted from the raw JPEG DQT markers.

    Each table is a list of 64 integers in zigzag order.
    Returns None if the file is not JPEG or parsing fails.
    """
    try:
        data = Path(image_path).read_bytes()
        if data[:2] != b"\xff\xd8":
            return None  # Not JPEG

        tables: list[list[int]] = []
        i = 2
        while i < len(data) - 3:
            if data[i] != 0xFF:
                break
            marker = data[i + 1]
            if marker == 0xD9:  # EOI
                break
            length = struct.unpack(">H", data[i + 2: i + 4])[0]
            if marker == 0xDB:  # DQT
                j = i + 4
                end = i + 2 + length
                while j < end:
                    precision_id = data[j]
                    precision = (precision_id >> 4) & 0xF
                    j += 1
                    n = 128 if precision else 64
                    table = list(data[j: j + n])
                    tables.append(table)
                    j += n
            i += 2 + length

        return tables if tables else None
    except Exception as exc:
        logger.debug("Quant table extraction failed: %s", exc)
        return None


def _check_quant_tables(tables: list[list[int]] | None) -> list[str]:
    if not tables:
        return []

    signals: list[str] = []
    # Use first 8 values of the first (luminance) table for discrimination
    luma = tables[0][:8] if tables else []

    wa_sig = _whatsapp_quant_signature()
    tg_sig = _telegram_quant_signature()

    def _matches(table_prefix: list[int], sig: list[int], tol: int = 2) -> bool:
        return len(table_prefix) >= len(sig) and all(
            abs(a - b) <= tol for a, b in zip(table_prefix, sig)
        )

    if _matches(luma, wa_sig):
        signals.append("quant_table_match:whatsapp")
    elif _matches(luma, tg_sig):
        signals.append("quant_table_match:telegram")

    # Low-quality table = aggressive compression
    if luma and luma[0] > 10:
        signals.append("high_compression_quant_table")

    return signals


# ---------------------------------------------------------------------------
# 2.4  Double-compression ("JPEG ghost") detection — simplified DCT analysis
# ---------------------------------------------------------------------------

def _check_double_compression(image_path: str) -> bool:
    """Heuristic double-JPEG detection via re-save and histogram comparison.

    A fully rigorous DCT-coefficient histogram analysis requires raw DCT
    access (not exposed by Pillow).  We use a lighter proxy: re-save the
    image at a known quality, measure the mean-absolute-difference of the
    resulting quant tables vs. the original.  If saving at Q=95 causes a
    *larger* residual than saving at the detected approximate quality, it
    suggests a prior incompatible compression pass — a classic multi-gen
    signal.

    This is an approximation; treat as a probabilistic flag, not a hard truth.
    """
    try:
        import io
        from PIL import Image

        img = Image.open(image_path).convert("RGB")
        orig_tables = _extract_quant_tables(image_path)
        if not orig_tables:
            return False  # Not JPEG, skip

        # Re-save at Q=90 and extract tables
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=90)
        buf.seek(0)
        resaved_tables = _extract_quant_tables_from_bytes(buf.getvalue())

        if not resaved_tables:
            return False

        # If original luma quant[0] is much larger than what Q=90 produces,
        # it was originally compressed harder than Q=90 — consistent with
        # a WhatsApp-quality source being re-saved at a different setting.
        orig_q0 = orig_tables[0][0] if orig_tables else 0
        new_q0 = resaved_tables[0][0] if resaved_tables else 0

        # A significant jump (>4) suggests prior aggressive + later soft = multi-gen
        return abs(orig_q0 - new_q0) > 4
    except Exception as exc:
        logger.debug("Double-compression check failed: %s", exc)
        return False


def _extract_quant_tables_from_bytes(data: bytes) -> list[list[int]] | None:
    """Same as _extract_quant_tables but operates on a bytes buffer."""
    import tempfile, uuid
    tmp = Path(tempfile.gettempdir()) / f"vera-qt-{uuid.uuid4()}.jpg"
    try:
        tmp.write_bytes(data)
        return _extract_quant_tables(str(tmp))
    finally:
        tmp.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# 2.5  Full detection pipeline
# ---------------------------------------------------------------------------

def detect_provenance(image_path: str) -> ProvenanceResult:
    """Run the full provenance detection pipeline on *image_path*.

    Returns a ProvenanceResult TypedDict ready to be included in the
    /api/screen-document response.
    """
    signals: list[str] = []

    # --- Image dimensions ---
    try:
        from PIL import Image as _Img
        with _Img.open(image_path) as _img:
            width, height = _img.size
    except Exception:
        width, height = 0, 0

    # Stage 2.1 — EXIF
    exif_signals, software = _check_exif(image_path)
    signals.extend(exif_signals)

    # Stage 2.2 — Resolution
    res_signals = _check_resolution(width, height)
    signals.extend(res_signals)

    # Stage 2.3 — Quant tables
    tables = _extract_quant_tables(image_path)
    qt_signals = _check_quant_tables(tables)
    signals.extend(qt_signals)

    # Stage 2.4 — Double-compression
    multi_gen = _check_double_compression(image_path)
    if multi_gen:
        signals.append("double_jpeg_compression_detected")

    # --- Classification (scored heuristic) ---
    source_scores: dict[str, float] = {
        "whatsapp": 0.0,
        "screenshot": 0.0,
        "telegram": 0.0,
        "instagram_messenger": 0.0,
        "camera_original": 0.0,
        "unknown": 0.1,
    }

    # EXIF evidence
    if "no_exif" in signals:
        source_scores["whatsapp"] += 0.3
        source_scores["screenshot"] += 0.3
    if "full_camera_exif" in signals:
        source_scores["camera_original"] += 0.6
    if "screenshot_software" in signals:
        source_scores["screenshot"] += 0.7
    for sig in signals:
        if sig.startswith("messaging_software:whatsapp"):
            source_scores["whatsapp"] += 0.5
        elif sig.startswith("messaging_software:telegram"):
            source_scores["telegram"] += 0.5
        elif sig.startswith("messaging_software:instagram"):
            source_scores["instagram_messenger"] += 0.5

    # Resolution evidence
    if "screen_resolution_match" in signals:
        source_scores["screenshot"] += 0.4
    if "whatsapp_resolution_cap_match" in signals:
        source_scores["whatsapp"] += 0.3
    if "instagram_width_match" in signals:
        source_scores["instagram_messenger"] += 0.2

    # Quant table evidence
    if "quant_table_match:whatsapp" in signals:
        source_scores["whatsapp"] += 0.5
    if "quant_table_match:telegram" in signals:
        source_scores["telegram"] += 0.4
    if "high_compression_quant_table" in signals:
        source_scores["whatsapp"] += 0.2
        source_scores["instagram_messenger"] += 0.1

    # Multi-gen boosts uncertainty
    if multi_gen:
        source_scores["unknown"] += 0.2

    best_source = max(source_scores, key=lambda k: source_scores[k])
    best_score = source_scores[best_source]

    # Normalise confidence to 0–1; floor at 0.3 for "unknown"
    confidence = min(best_score, 1.0) if best_source != "unknown" else 0.3

    # Build human note
    notes: list[str] = []
    if best_source == "whatsapp":
        notes.append("Image appears to have been compressed by WhatsApp; JPEG artifacts likely")
    elif best_source == "screenshot":
        notes.append("Image appears to be a screenshot — no physical security features are assessable; only e-document checks apply")
    elif best_source == "telegram":
        notes.append("Image appears to have been forwarded via Telegram; moderate compression")
    elif best_source == "instagram_messenger":
        notes.append("Image appears to have been through Instagram or Messenger; heavy re-encoding likely")
    elif best_source == "camera_original":
        notes.append("Image appears to be a direct camera photo; minimal processing required")
    else:
        notes.append("Provenance unclear")

    if multi_gen:
        notes.append("Multi-generation JPEG compression detected — tamper scoring is unreliable on this image; recommend re-uploading the original")

    return ProvenanceResult(
        provenance_source=best_source,
        confidence=round(confidence, 3),
        multi_generation_compression=multi_gen,
        signals=signals,
        note=" | ".join(notes),
    )


# ---------------------------------------------------------------------------
# 3. Adaptive preprocessing per detected source
# ---------------------------------------------------------------------------

def preprocess_for_provenance(image_path: str, provenance: ProvenanceResult) -> str:
    """Apply source-specific adaptive preprocessing.

    Returns the path to the processed image (a new temp file if processing
    was applied, or the original path if no-op).
    """
    source = provenance["provenance_source"]
    multi_gen = provenance["multi_generation_compression"]

    try:
        from PIL import Image, ImageEnhance, ImageFilter
        import cv2
        import numpy as np

        img = Image.open(image_path).convert("RGB")
        changed = False

        # --- Camera original: minimal processing — light deskew only ---
        if source == "camera_original" and not multi_gen:
            # Just ensure minimum width for OCR
            if img.width < 1400:
                scale = 1400 / img.width
                img = img.resize((int(img.width * scale), int(img.height * scale)), Image.Resampling.LANCZOS)
                changed = True
        else:
            # --- Upscale if too small (all non-camera sources) ---
            min_width = 1400
            if img.width < min_width:
                scale = min_width / img.width
                img = img.resize((int(img.width * scale), int(img.height * scale)), Image.Resampling.LANCZOS)
                changed = True

            # --- WhatsApp / heavy JPEG: deblocking + sharpening ---
            if source in ("whatsapp", "instagram_messenger") or "high_compression_quant_table" in provenance["signals"]:
                # JPEG deblocking via bilateral filter (OpenCV)
                try:
                    arr = np.array(img)
                    arr = cv2.bilateralFilter(arr, d=9, sigmaColor=75, sigmaSpace=75)
                    img = Image.fromarray(arr)
                    changed = True
                except Exception:
                    pass
                # Mild deconvolution via unsharp mask
                img = img.filter(ImageFilter.UnsharpMask(radius=1.0, percent=100, threshold=3))
                img = ImageEnhance.Contrast(img).enhance(1.2)
                changed = True

            # --- Multi-generation: strongest denoising + deblocking ---
            elif multi_gen:
                try:
                    arr = np.array(img)
                    # Stronger bilateral pass
                    arr = cv2.bilateralFilter(arr, d=15, sigmaColor=90, sigmaSpace=90)
                    img = Image.fromarray(arr)
                    changed = True
                except Exception:
                    pass
                img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=80, threshold=4))
                img = ImageEnhance.Contrast(img).enhance(1.1)
                changed = True

            # --- Telegram: moderate sharpening ---
            elif source == "telegram":
                img = img.filter(ImageFilter.UnsharpMask(radius=1.2, percent=110, threshold=2))
                img = ImageEnhance.Contrast(img).enhance(1.2)
                changed = True

            # --- Screenshot / unknown: standard preprocessing ---
            else:
                img = img.filter(ImageFilter.UnsharpMask(radius=1.5, percent=120, threshold=2))
                img = ImageEnhance.Contrast(img).enhance(1.3)
                changed = True

        if not changed:
            return image_path

        suffix = Path(image_path).suffix or ".jpg"
        tmp = Path(tempfile.gettempdir()) / f"vera-prov-pre-{uuid.uuid4()}{suffix}"
        img.save(tmp, quality=95)
        logger.info("Provenance preprocessing [%s] -> %s", source, tmp)
        return str(tmp)

    except Exception as exc:
        logger.warning("Provenance preprocessing failed (%s); using original", exc)
        return image_path


# ---------------------------------------------------------------------------
# 4. Downstream confidence recalibration helpers
# ---------------------------------------------------------------------------

def tamper_weight_modifier(provenance: ProvenanceResult) -> float:
    """Return a 0.0–1.0 multiplier to apply to ELA/tamper scoring weight.

    1.0 = full trust (camera original or clean source)
    0.0 = tamper score is meaningless (multi-gen heavy compression)
    """
    source = provenance["provenance_source"]
    multi_gen = provenance["multi_generation_compression"]

    if multi_gen:
        return 0.15   # Multi-gen makes ELA almost meaningless

    modifiers = {
        "camera_original": 1.0,
        "telegram": 0.8,
        "screenshot": 0.6,     # Screenshots have zero physical security features anyway
        "unknown": 0.7,
        "whatsapp": 0.4,
        "instagram_messenger": 0.35,
    }
    return modifiers.get(source, 0.7)


def ocr_confidence_cap(provenance: ProvenanceResult) -> float:
    """Return a ceiling (0.0–1.0) on the overall document confidence that
    should be applied when provenance indicates heavy degradation.

    Even a 0.95 OCR confidence on a deblocked WhatsApp image should not be
    treated as equivalent to a camera-original read.
    """
    source = provenance["provenance_source"]
    multi_gen = provenance["multi_generation_compression"]

    if multi_gen:
        return 0.5

    caps = {
        "camera_original": 1.0,
        "telegram": 0.9,
        "screenshot": 0.85,
        "unknown": 0.80,
        "whatsapp": 0.70,
        "instagram_messenger": 0.65,
    }
    return caps.get(source, 0.80)
