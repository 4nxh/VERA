"""CLI for batch synthetic document generation with provenance degradation."""

import argparse
import csv
import json
import os
import random
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

from PIL import Image

from mock_generator import (
    generate_mock_document,
    procedural_gradient,
    procedural_noise,
    render_document
)


def apply_whatsapp_compression(image: Image.Image) -> Image.Image:
    """Simulate WhatsApp compression artifacts."""
    # Save with low quality to simulate WhatsApp re-encoding
    temp_path = Path("/tmp/whatsapp_temp.jpg")
    image.save(temp_path, "JPEG", quality=60, optimize=True)
    result = Image.open(temp_path)
    temp_path.unlink()
    return result


def apply_telegram_compression(image: Image.Image) -> Image.Image:
    """Simulate Telegram compression artifacts."""
    temp_path = Path("/tmp/telegram_temp.jpg")
    image.save(temp_path, "JPEG", quality=75, optimize=True)
    result = Image.open(temp_path)
    temp_path.unlink()
    return result


def apply_screenshot_effect(image: Image.Image) -> Image.Image:
    """Simulate screenshot artifacts (add UI chrome, perfect edges)."""
    draw = Image.new("RGBA", image.size, (0, 0, 0, 0))
    
    # Add simulated UI chrome at edges
    width, height = image.size
    chrome_color = (200, 200, 200, 50)
    
    # Top status bar
    draw.rectangle([(0, 0), (width, int(height * 0.02))], fill=chrome_color)
    
    # Combine
    composite = Image.alpha_composite(image.convert("RGBA"), draw)
    return composite.convert("RGB")


def apply_multi_generation(image: Image.Image) -> Image.Image:
    """Simulate multi-generation compression (repeated re-encoding)."""
    # Apply compression multiple times
    for _ in range(3):
        temp_path = Path("/tmp/multi_gen_temp.jpg")
        image.save(temp_path, "JPEG", quality=random.randint(50, 70))
        image = Image.open(temp_path)
        temp_path.unlink()
    return image


def apply_blur(image: Image.Image) -> Image.Image:
    """Simulate motion blur or out-of-focus blur."""
    # Simple box blur simulation
    return image.resize((image.width // 4, image.height // 4), Image.BILINEAR) \
               .resize(image.size, Image.BILINEAR)


PROVENANCE_TRANSFORMS = {
    "clean": lambda img: img,
    "whatsapp": apply_whatsapp_compression,
    "telegram": apply_telegram_compression,
    "screenshot": apply_screenshot_effect,
    "multi_generation": apply_multi_generation,
    "low_quality": apply_blur
}


def generate_batch(
    doc_types: list[str],
    layout_dirs: dict[str, Path],
    count_per_type: int,
    provenance_conditions: list[str],
    output_dir: Path,
    manifest_path: Path
) -> list[dict]:
    """Generate a balanced batch of synthetic documents."""
    
    output_dir.mkdir(parents=True, exist_ok=True)
    
    records = []
    
    for doc_type in doc_types:
        print(f"\nProcessing {doc_type}...")
        
        # Get layouts for this document type
        layout_dir = layout_dirs.get(doc_type)
        layout_files = []
        if layout_dir and layout_dir.exists():
            layout_files = list(layout_dir.glob("*.json"))
        
        if not layout_files:
            layout_files = [None]  # Use default layout
        
        for layout_file in layout_files:
            layout_id = layout_file.stem if layout_file else "default"
            
            for provenance in provenance_conditions:
                print(f"  Generating {count_per_type} {doc_type} ({layout_id}, {provenance})...")
                
                for i in range(count_per_type):
                    seed = random.randint(0, 999999)
                    
                    # Generate document
                    image_path, gt_path = generate_mock_document(
                        doc_type=doc_type,
                        layout_path=layout_file,
                        variant_id=f"{layout_id}_{provenance}",
                        seed=seed,
                        output_dir=output_dir
                    )
                    
                    # Apply provenance transformation
                    image = Image.open(image_path)
                    transformed = PROVENANCE_TRANSFORMS[provenance](image)
                    transformed.save(image_path)
                    
                    # Record metadata
                    record = {
                        "filename": image_path.name,
                        "doc_type": doc_type,
                        "layout_variant": layout_id,
                        "provenance_condition": provenance,
                        "ground_truth_path": gt_path.name,
                        "seed": seed,
                        "generated_at": datetime.now().isoformat()
                    }
                    records.append(record)
    
    # Write manifest
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    with open(manifest_path, "w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=records[0].keys())
        writer.writeheader()
        writer.writerows(records)
    
    print(f"\nGenerated {len(records)} documents")
    print(f"Manifest saved to {manifest_path}")
    
    return records


def main():
    parser = argparse.ArgumentParser(description="Generate batch of synthetic document images")
    parser.add_argument("--doc-types", "-t", nargs="+", default=["aadhaar", "pan", "driving_licence", "voter_id", "passport"],
                       help="Document types to generate")
    parser.add_argument("--layout-dirs", "-l", nargs="+", default=[],
                       help="Layout directories per document type (format: type=path)")
    parser.add_argument("--count", "-c", type=int, default=5,
                       help="Number of documents per type per layout per provenance")
    parser.add_argument("--provenance", "-p", nargs="+", 
                       default=["clean", "whatsapp", "screenshot"],
                       choices=["clean", "whatsapp", "telegram", "screenshot", "multi_generation", "low_quality"],
                       help="Provenance degradation conditions")
    parser.add_argument("--output-dir", "-o", type=str, default="output/synthetic_dataset",
                       help="Output directory for generated images")
    parser.add_argument("--manifest", "-m", type=str, default="output/synthetic_dataset/manifest.csv",
                       help="Manifest CSV output path")
    
    args = parser.parse_args()
    
    # Parse layout directories
    layout_dirs = {}
    for layout_arg in args.layout_dirs:
        if "=" in layout_arg:
            doc_type, path = layout_arg.split("=", 1)
            layout_dirs[doc_type] = Path(path)
    
    # Generate batch
    records = generate_batch(
        doc_types=args.doc_types,
        layout_dirs=layout_dirs,
        count_per_type=args.count,
        provenance_conditions=args.provenance,
        output_dir=Path(args.output_dir),
        manifest_path=Path(args.manifest)
    )
    
    # Print summary
    print("\n" + "=" * 60)
    print("GENERATION SUMMARY")
    print("=" * 60)
    
    # Group by doc_type and provenance
    summary = {}
    for record in records:
        key = (record["doc_type"], record["provenance_condition"])
        summary[key] = summary.get(key, 0) + 1
    
    for (doc_type, prov), count in sorted(summary.items()):
        print(f"  {doc_type:15s} | {prov:20s} | {count:3d} images")
    
    print("=" * 60)
    print(f"Total: {len(records)} images")


if __name__ == "__main__":
    main()
