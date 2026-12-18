"""EXIF metadata extraction and forensic analysis.

Checks performed
----------------
1. Editing-software detection — scans Software and ProcessingSoftware EXIF tags for signatures of tools like
   Photoshop, GIMP, Canva, etc.
2. Timestamp anomaly — flags when DateTime (modify) precedes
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
_SOFTWARE_TAGS = ("Software", "ProcessingSoftware")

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
    entries = dict(raw)
    if 34665 in raw:  # Exif IFD (contains DateTimeOriginal and offset tags)
        entries.update(raw.get_ifd(34665))
    for tag_id, value in entries.items():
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
    values = [exif[tag] for tag in _SOFTWARE_TAGS if exif.get(tag)]
    for value in values:
        if any(signature in value.casefold() for signature in _EDITING_SIGNATURES):
            return value, True
    return (values[0] if values else None), False


def _check_timestamp_anomaly(
    exif: dict[str, str],
) -> tuple[bool, str | None]:
    """Return (anomaly_detected, human_readable_explanation_or_None)."""
    original_str = exif.get("DateTimeOriginal")
    modify_str = exif.get("DateTime")
    if not original_str or not modify_str:
        return False, None
    capture_offset = exif.get("OffsetTimeOriginal", "")
    save_offset = exif.get("OffsetTime", "")
    if bool(capture_offset) != bool(save_offset):
        return False, None
    fmt = _EXIF_DT_FMT + ("%z" if capture_offset else "")
    try:
        original_dt = datetime.strptime(original_str + capture_offset, fmt)
        modify_dt = datetime.strptime(modify_str + save_offset, fmt)
    except ValueError:
        return False, None
    if modify_dt < original_dt:
        return True, "Recorded modification precedes capture. Check the camera clock and time zone."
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
        with Image.open(image_path) as image:
            exif = _resolve_exif(image)
    except Exception as exc:
        raise ValueError(f"Cannot open image at {image_path!r}: {exc}") from exc

    exif_present = bool(exif)

    software_tag, is_editing_tool = _detect_software(exif)
    editing_software_detected = software_tag if is_editing_tool else None

    timestamp_anomaly, timestamp_detail = _check_timestamp_anomaly(exif)
    has_camera_metadata = any(tag in exif for tag in _CAMERA_TAGS)

    # Collect flags for the consumer
    flags: list[str] = []
    if editing_software_detected:
        flags.append(f"Editing software in metadata: {editing_software_detected}")
    if timestamp_anomaly and timestamp_detail:
        flags.append(f"Timestamp anomaly: {timestamp_detail}")

    # Build verdict
    if editing_software_detected:
        verdict = f"FLAG — editing software signature found: {editing_software_detected}"
    elif timestamp_anomaly and timestamp_detail:
        verdict = f"FLAG — timestamp anomaly: {timestamp_detail}"
    elif not exif_present:
        verdict = "UNAVAILABLE — no EXIF metadata to assess"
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
