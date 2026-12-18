"""Generate synthetic test documents for SIH26188 demonstration.

Produces four clearly watermarked sample files in this directory:

  sample_valid.jpg              – Aadhaar-style card, Verhoeff-valid number,
                                  clean JPEG (no editing artefacts)
  sample_tampered.jpg           – Same base but with a photo patch saved at
                                  a very different JPEG quality — ELA will
                                  visibly flag the substituted region
  sample_invalid_checksum.jpg   – Aadhaar-style card whose last digit is
                                  deliberately wrong (Verhoeff check fails)
  sample_pan_valid.jpg          – PAN-style card with a format-valid PAN number

IMPORTANT
---------
These are wholly fictitious documents.  No real personal data, real
government document templates, or official logos are used.  Every generated
image carries a prominent diagonal watermark and an explicit disclaimer.

Usage
-----
    python backend/sample_docs/generate_samples.py

Requirements: Pillow (already in requirements.txt).
"""

from __future__ import annotations

import io
import sys
from pathlib import Path
from typing import NamedTuple

from PIL import Image, ImageDraw, ImageFont

# ---------------------------------------------------------------------------
# Allow running as a top-level script (adds the backend directory to sys.path)
# ---------------------------------------------------------------------------
sys.path.insert(0, str(Path(__file__).parents[1]))
from modules.checksum_validator import _verhoeff_check_digit  # noqa: E402

# ---------------------------------------------------------------------------
# Output directory
# ---------------------------------------------------------------------------
OUT = Path(__file__).parent

# ---------------------------------------------------------------------------
# Canvas dimensions
# ---------------------------------------------------------------------------
W, H = 1200, 760

# ---------------------------------------------------------------------------
# Colour palette
# ---------------------------------------------------------------------------
BG_AADHAAR = "#f0ede4"
BG_PAN = "#fafaf5"
HEADER_BG_AADHAAR = "#1a3a5c"
HEADER_BG_PAN = "#8b0000"
HEADER_FG = "#ffffff"
BODY_FG = "#1a1a1a"
LABEL_FG = "#666666"
PHOTO_BG = "#c8d8e8"
FOOTER_BG = "#f5f5f5"
WATERMARK_RGBA = (180, 30, 30, 155)   # translucent red diagonal stamp
RULE_COLOR = "#cccccc"
ACCENT_AADHAAR = "#e8a020"


# ---------------------------------------------------------------------------
# Font helper
# ---------------------------------------------------------------------------

def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    """Return the best TrueType font available at *size*."""
    candidates: list[str]
    if bold:
        candidates = [
            r"C:\Windows\Fonts\arialbd.ttf",
            r"C:\Windows\Fonts\calibrib.ttf",
            r"C:\Windows\Fonts\verdanab.ttf",
        ]
    else:
        candidates = [
            r"C:\Windows\Fonts\arial.ttf",
            r"C:\Windows\Fonts\calibri.ttf",
            r"C:\Windows\Fonts\verdana.ttf",
        ]
    for path in candidates:
        try:
            return ImageFont.truetype(path, size)
        except (IOError, OSError):
            continue
    # PIL >= 10 supports size parameter
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


# Pre-build font instances (reduces overhead when drawing many elements)
class _Fonts(NamedTuple):
    h1: ImageFont.FreeTypeFont | ImageFont.ImageFont
    h2: ImageFont.FreeTypeFont | ImageFont.ImageFont
    body: ImageFont.FreeTypeFont | ImageFont.ImageFont
    label: ImageFont.FreeTypeFont | ImageFont.ImageFont
    small: ImageFont.FreeTypeFont | ImageFont.ImageFont
    wm: ImageFont.FreeTypeFont | ImageFont.ImageFont   # watermark


def _make_fonts() -> _Fonts:
    return _Fonts(
        h1=_font(30, bold=True),
        h2=_font(22, bold=True),
        body=_font(20),
        label=_font(14),
        small=_font(13),
        wm=_font(36, bold=True),
    )


# ---------------------------------------------------------------------------
# Watermark
# ---------------------------------------------------------------------------

_WATERMARK_TEXT = "SAMPLE — FOR SIH DEMONSTRATION ONLY — NOT A REAL DOCUMENT"


def _apply_watermark(image: Image.Image, fonts: _Fonts) -> Image.Image:
    """Stamp a diagonal watermark across the entire image."""
    overlay = Image.new("RGBA", image.size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    # Tile vertically so the text always covers the image when rotated
    for y in range(-H, H * 2, 190):
        draw.text((-50, y), _WATERMARK_TEXT, font=fonts.wm, fill=WATERMARK_RGBA)
    rotated = overlay.rotate(25, expand=False)
    base = image.convert("RGBA")
    combined = Image.alpha_composite(base, rotated)
    return combined.convert("RGB")


# ---------------------------------------------------------------------------
# Shared drawing primitives
# ---------------------------------------------------------------------------

def _rule(draw: ImageDraw.ImageDraw, y: int, x0: int = 30, x1: int = W - 30) -> None:
    draw.line((x0, y, x1, y), fill=RULE_COLOR, width=1)


def _field(
    draw: ImageDraw.ImageDraw,
    x: int, y: int,
    label: str, value: str,
    fonts: _Fonts,
) -> int:
    """Draw a label/value pair; return the next y position."""
    draw.text((x, y), label.upper(), font=fonts.label, fill=LABEL_FG)
    draw.text((x, y + 20), value, font=fonts.body, fill=BODY_FG)
    return y + 68


def _photo_placeholder(
    draw: ImageDraw.ImageDraw,
    x: int, y: int, w: int, h: int,
    fonts: _Fonts,
) -> None:
    draw.rectangle((x, y, x + w, y + h), fill=PHOTO_BG, outline="#8899aa", width=2)
    draw.text((x + w // 2 - 22, y + h // 2 - 12), "PHOTO", font=fonts.label, fill="#668899")


# ---------------------------------------------------------------------------
# Aadhaar-style card
# ---------------------------------------------------------------------------

def _draw_aadhaar(aadhaar_number: str, fonts: _Fonts) -> Image.Image:
    img = Image.new("RGB", (W, H), BG_AADHAAR)
    d = ImageDraw.Draw(img)

    # ── Header ──────────────────────────────────────────────────────────────
    d.rectangle((0, 0, W, 90), fill=HEADER_BG_AADHAAR)
    d.text((30, 16), "Government of India", font=fonts.h1, fill=HEADER_FG)
    d.text((30, 56), "Unique Identification Authority of India  ·  uidai.gov.in",
           font=fonts.label, fill="#a0c0d8")

    # ── Sub-header band ──────────────────────────────────────────────────────
    d.rectangle((0, 90, W, 130), fill="#e0eaf5")
    d.text((30, 100), "AADHAAR", font=fonts.h2, fill=HEADER_BG_AADHAAR)
    d.text((200, 106), "Unique Identity Document", font=fonts.small, fill="#445566")

    # ── Photo box (left column) ──────────────────────────────────────────────
    _photo_placeholder(d, 40, 150, 240, 310, fonts)

    # ── Aadhaar number badge below photo ─────────────────────────────────────
    formatted = f"{aadhaar_number[:4]}  {aadhaar_number[4:8]}  {aadhaar_number[8:]}"
    d.rectangle((40, 475, 280, 518), fill=HEADER_BG_AADHAAR)
    d.text((52, 484), formatted, font=fonts.h2, fill=HEADER_FG)

    # ── Fields (right column) ────────────────────────────────────────────────
    fx, y = 340, 155
    y = _field(d, fx, y, "Name", "DEMO CITIZEN", fonts)
    y = _field(d, fx, y, "Date of Birth", "01/01/1990", fonts)
    y = _field(d, fx, y, "Gender", "MALE", fonts)
    _rule(d, y - 8, x0=fx)
    y = _field(d, fx, y, "Address",
               "123, Sample Lane, Demo District\nDemo City, Demo State — 110001", fonts)

    # ── Footer ───────────────────────────────────────────────────────────────
    d.rectangle((0, H - 52, W, H), fill=FOOTER_BG)
    _rule(d, H - 52)
    d.text((30, H - 36), "uidai.gov.in", font=fonts.small, fill="#445566")
    d.text((W - 420, H - 36),
           "SYNTHETIC SAMPLE — Government of India — SIH26188 Demo",
           font=fonts.small, fill="#999999")

    return img


# ---------------------------------------------------------------------------
# PAN-style card
# ---------------------------------------------------------------------------

def _draw_pan(pan_number: str, fonts: _Fonts) -> Image.Image:
    img = Image.new("RGB", (W, H), BG_PAN)
    d = ImageDraw.Draw(img)

    # ── Header ──────────────────────────────────────────────────────────────
    d.rectangle((0, 0, W, 90), fill=HEADER_BG_PAN)
    d.text((30, 16), "Income Tax Department", font=fonts.h1, fill=HEADER_FG)
    d.text((30, 56), "Government of India  ·  incometaxindia.gov.in",
           font=fonts.label, fill="#ffcccc")

    d.rectangle((0, 90, W, 130), fill="#f5e8e8")
    d.text((30, 100), "PERMANENT ACCOUNT NUMBER CARD", font=fonts.small, fill=HEADER_BG_PAN)

    # ── Photo box ────────────────────────────────────────────────────────────
    _photo_placeholder(d, 40, 150, 200, 260, fonts)

    # ── PAN number badge ─────────────────────────────────────────────────────
    d.rectangle((40, 425, 440, 468), fill=HEADER_BG_PAN)
    d.text((55, 434), f"PAN:  {pan_number}", font=fonts.h2, fill=HEADER_FG)

    # ── Fields ───────────────────────────────────────────────────────────────
    fx, y = 280, 155
    y = _field(d, fx, y, "Name", "DEMO CITIZEN", fonts)
    y = _field(d, fx, y, "Father's Name", "FATHER OF DEMO CITIZEN", fonts)
    y = _field(d, fx, y, "Date of Birth", "01/01/1990", fonts)

    # ── Footer ───────────────────────────────────────────────────────────────
    d.rectangle((0, H - 52, W, H), fill=FOOTER_BG)
    _rule(d, H - 52)
    d.text((30, H - 36), "incometaxindia.gov.in", font=fonts.small, fill=HEADER_BG_PAN)
    d.text((W - 420, H - 36),
           "SYNTHETIC SAMPLE — Income Tax Dept — SIH26188 Demo",
           font=fonts.small, fill="#999999")

    return img


# ---------------------------------------------------------------------------
# ELA tamper patch
# ---------------------------------------------------------------------------

def _build_patch_low_quality(fonts: _Fonts) -> Image.Image:
    """Create a visually distinct photo-area replacement patch.

    The patch is saved at JPEG quality=25 and reloaded, giving it a very
    different DCT-block history from the high-quality base image.  When ELA
    re-saves the composite at a fixed quality, the mismatched blocks produce
    bright anomalous regions in the heatmap.
    """
    patch = Image.new("RGB", (240, 310), "#3a6a9a")
    pd = ImageDraw.Draw(patch)
    pd.ellipse((30, 20, 210, 200), fill="#7ab0d8", outline="#2a4a7a", width=4)
    pd.rectangle((50, 200, 190, 300), fill="#5a8ab0")
    pd.text((62, 245), "REPLACED", font=fonts.label, fill="#ffffff")

    buf = io.BytesIO()
    patch.save(buf, format="JPEG", quality=25)   # deliberately very low quality
    buf.seek(0)
    return Image.open(buf).convert("RGB")


# ---------------------------------------------------------------------------
# Public generator functions
# ---------------------------------------------------------------------------

def generate_valid_aadhaar(out_path: Path, fonts: _Fonts) -> None:
    """Clean Aadhaar-style card with a Verhoeff-valid number."""
    prefix = "12345678901"
    check = _verhoeff_check_digit(prefix)
    number = prefix + str(check)

    base = _draw_aadhaar(number, fonts)
    wm = _apply_watermark(base, fonts)
    wm.save(out_path, format="JPEG", quality=95, optimize=True)
    print(f"  ✔  {out_path.name:<40} Aadhaar: {number[:4]} {number[4:8]} {number[8:]}  (Verhoeff VALID)")


def generate_tampered_aadhaar(out_path: Path, fonts: _Fonts) -> None:
    """Aadhaar-style card with a pasted photo region that ELA will detect.

    Three-step process:
    1. Render + save at quality=95 (establishes a uniform JPEG block history).
    2. Reload and paste a quality=25 patch over the photo area.
    3. Watermark and save at quality=95 — the pasted region now has
       mismatched JPEG compression history, which ELA will flag as suspicious.
    """
    prefix = "12345678901"
    check = _verhoeff_check_digit(prefix)
    number = prefix + str(check)

    # Step 1 — render clean base at high quality
    base = _draw_aadhaar(number, fonts)
    tmp_path = out_path.with_name("_tmp_ela_base.jpg")
    base.save(tmp_path, format="JPEG", quality=95)

    # Step 2 — reload and paste the low-quality patch
    composite = Image.open(tmp_path).convert("RGB")
    tmp_path.unlink()
    patch = _build_patch_low_quality(fonts)
    composite.paste(patch, (40, 150))   # photo region coordinates

    # Step 3 — watermark and save
    wm = _apply_watermark(composite, fonts)
    wm.save(out_path, format="JPEG", quality=95, optimize=True)
    print(f"  ✔  {out_path.name:<40} Photo region tampered — ELA WILL FLAG")


def generate_invalid_checksum_aadhaar(out_path: Path, fonts: _Fonts) -> None:
    """Aadhaar-style card with a deliberately wrong Verhoeff check digit."""
    prefix = "12345678901"
    valid_check = _verhoeff_check_digit(prefix)
    bad_check = (valid_check + 1) % 10      # off by one — will always fail
    number = prefix + str(bad_check)

    base = _draw_aadhaar(number, fonts)
    wm = _apply_watermark(base, fonts)
    wm.save(out_path, format="JPEG", quality=95, optimize=True)
    print(
        f"  ✔  {out_path.name:<40} Aadhaar: {number}  "
        f"(check digit {bad_check} — should be {valid_check}  → Verhoeff FAILS)"
    )


def generate_valid_pan(out_path: Path, fonts: _Fonts) -> None:
    """PAN-style card with a format-valid PAN number.

    ABCPE1234F:
      • [A-Z]{5} = ABCPE  ✔
      • [0-9]{4} = 1234   ✔
      • [A-Z]{1} = F      ✔
      • 4th character 'P' → holder type Individual  ✔
    """
    pan = "ABCPE1234F"
    base = _draw_pan(pan, fonts)
    wm = _apply_watermark(base, fonts)
    wm.save(out_path, format="JPEG", quality=95, optimize=True)
    print(f"  ✔  {out_path.name:<40} PAN: {pan}  (format VALID, holder type: Individual)")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print("\nSIH26188 — Synthetic Test Document Generator")
    print("=" * 60)
    fonts = _make_fonts()
    generate_valid_aadhaar(OUT / "sample_valid.jpg", fonts)
    generate_tampered_aadhaar(OUT / "sample_tampered.jpg", fonts)
    generate_invalid_checksum_aadhaar(OUT / "sample_invalid_checksum.jpg", fonts)
    generate_valid_pan(OUT / "sample_pan_valid.jpg", fonts)
    print("=" * 60)
    print(f"All samples written to: {OUT}")
    print(
        "\nReminder: these are wholly fictitious documents for SIH26188"
        " demonstration only.\nDo not use real personal data with this system.\n"
    )
