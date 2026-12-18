"""EXIF metadata extraction and forensic analysis.

Checks performed
----------------
1. Editing-software detection — scans Software, ProcessingSoftware,
   HostComputer, and Artist EXIF tags for signatures of tools like
   Photoshop, GIMP, Canva, etc.
2. Timestamp anomaly — flags when DateTime (modify) is later than
   DateTimeOriginal (capture).
3. Missing camera metadata — genuine phone/camera photos carry Make and
   Model; screenshots and digital document files typically do not.

All EXIF tag IDs are resolved to human-readable names via PIL.ExifTags.TAGS
so the output is immediately comprehensible to a judge without needing to
look up EXIF numeric codes.
"""

from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from PIL import Image
from PIL.ExifTags import TAGS

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_EDITING_SIGNATURES: tuple[str, ...] = (
    "photoshop",
    "gimp",
    "adobe",
    "canva",
    "paint.net",
    "lightroom",
    "affinity",
    "snapseed",
    "picsart",
    "pixlr",
    "fotor",
    "picasa",
    "imagemagick",
    "inkscape",
    "rawtherapee",
    "darktable",
    "capture one",
)

# Tag names in which we look for editing software signatures
_SOFTWARE_TAGS: frozenset[str] = frozenset(
    {"Software", "ProcessingSoftware", "HostComputer", "Artist"}
)

# Tag names for creation/capture timestamps
_CREATION_TAGS: frozenset[str] = frozenset({"DateTimeOriginal", "DateTimeDigitized"})

# Tag name for last-modification timestamp
_MODIFY_TAGS: frozenset[str] = frozenset({"DateTime"})

# Tag names that indicate a real camera took the photo
_CAMERA_TAGS: frozenset[str] = frozenset({"Make", "Model", "LensMake", "LensModel"})

_EXIF_DT_FMT = "%Y:%m:%d %H:%M:%S"


# ---------------------------------------------------------------------------
# EXIF extraction
# ---------------------------------------------------------------------------

def _resolve_exif(image: Image.Image) -> dict[str, str]:
    """Return {tag_name: str_value} for all EXIF entries in *image*."""
    raw = image.getexif()
    resolved: dict[str, str] = {}
    for tag_id, value in raw.items():
        name = TAGS.get(tag_id, f"Tag_{tag_id:#06x}")
        resolved[name] = str(value)
    return resolved


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------

def _detect_software(exif: dict[str, str]) -> tuple[str | None, bool]:
    """Return (software_tag_value, is_editing_tool).

    *software_tag_value* is whatever string is in the Software/similar tag.
    *is_editing_tool* is True when the value matches a known editor signature.
    """
    for tag in _SOFTWARE_TAGS:
        value = exif.get(tag)
        if not value:
            continue
        lower = value.lower()
        is_editor = any(sig in lower for sig in _EDITING_SIGNATURES)
        return value, is_editor
    return None, False


def _check_timestamp_anomaly(
    exif: dict[str, str],
) -> tuple[bool, str | None]:
    """Return (anomaly_detected, human_readable_explanation_or_None)."""
    original_str = next(
        (exif[t] for t in _CREATION_TAGS if t in exif), None
    )
    modify_str = next(
        (exif[t] for t in _MODIFY_TAGS if t in exif), None
    )
    if not original_str or not modify_str:
        return False, None
    try:
        original_dt = datetime.strptime(original_str, _EXIF_DT_FMT)
        modify_dt = datetime.strptime(modify_str, _EXIF_DT_FMT)
    except ValueError:
        return False, None
    if modify_dt > original_dt:
        delta = modify_dt - original_dt
        total_hours = delta.days * 24 + delta.seconds // 3600
        minutes = (delta.seconds % 3600) // 60
        detail = (
            f"Modified {delta.days}d {total_hours % 24}h {minutes}m after capture "
            f"(captured: {original_str}, last modified: {modify_str})"
        )
        return True, detail
    return False, None


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def analyze_metadata(image_path: str) -> dict[str, Any]:
    """Extract and forensically evaluate EXIF metadata from *image_path*.

    Returns a dict with:
      exif_present              – bool
      editing_software_detected – str | None   (the software tag value, if it's an editor)
      software_tag              – str | None   (raw software tag, regardless of type)
      timestamp_anomaly         – bool
      timestamp_detail          – str | None
      has_camera_metadata       – bool
      flags                     – list[str]  (human-readable flag descriptions)
      verdict                   – plain-English summary string
      exif_fields               – dict[str, str]  (all resolved EXIF tags)
    """
    try:
        image = Image.open(image_path)
    except Exception as exc:
        raise ValueError(f"Cannot open image at {image_path!r}: {exc}") from exc

    exif = _resolve_exif(image)
    exif_present = bool(exif)

    software_tag, is_editing_tool = _detect_software(exif)
    editing_software_detected = software_tag if is_editing_tool else None

    timestamp_anomaly, timestamp_detail = _check_timestamp_anomaly(exif)
    has_camera_metadata = any(tag in exif for tag in _CAMERA_TAGS)

    # Collect flags for the consumer
    flags: list[str] = []
    if editing_software_detected:
        flags.append(f"Editing software in metadata: {editing_software_detected}")
    elif software_tag:
        flags.append(f"Software tag present: {software_tag}")
    if timestamp_anomaly and timestamp_detail:
        flags.append(f"Timestamp anomaly: {timestamp_detail}")
    if not exif_present:
        flags.append(
            "EXIF metadata is completely absent "
            "(screenshot, digital composite, or heavily stripped file)"
        )
    elif not has_camera_metadata:
        flags.append(
            "No camera Make/Model — likely a screenshot, digital document, or scan"
        )

    # Build verdict
    if editing_software_detected:
        verdict = f"FLAG — editing software signature found: {editing_software_detected}"
    elif timestamp_anomaly and timestamp_detail:
        verdict = f"FLAG — timestamp anomaly: {timestamp_detail}"
    elif not exif_present:
        verdict = "FLAG — EXIF metadata completely absent (screenshot or stripped file)"
    elif flags:
        verdict = "WARN — metadata present but incomplete; " + "; ".join(flags)
    else:
        verdict = "PASS — no metadata red flags detected"

    return {
        "exif_present": exif_present,
        "editing_software_detected": editing_software_detected,
        "software_tag": software_tag,
        "timestamp_anomaly": timestamp_anomaly,
        "timestamp_detail": timestamp_detail,
        "has_camera_metadata": has_camera_metadata,
        "flags": flags,
        "verdict": verdict,
        "exif_fields": exif,
    }
