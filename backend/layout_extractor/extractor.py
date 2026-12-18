"""Offline layout extractor that reads annotated datasets and emits layout JSONs."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

import cv2
import numpy as np


def check_source_license(source_dir: Path) -> bool:
    """Check if SOURCE_LICENSE.txt exists and contains required information."""
    license_file = source_dir / "SOURCE_LICENSE.txt"
    if not license_file.exists():
        print(f"WARNING: No SOURCE_LICENSE.txt found in {source_dir}", file=sys.stderr)
        print("WARNING: Refusing to process directory without explicit license", file=sys.stderr)
        return False
    
    content = license_file.read_text()
    required_keywords = ["license", "derivative", "use", "attribution"]
    if not any(kw in content.lower() for kw in required_keywords):
        print(f"WARNING: SOURCE_LICENSE.txt exists but doesn't mention derivative use", file=sys.stderr)
        print(f"WARNING: Content preview: {content[:200]}", file=sys.stderr)
        return False
    
    return True


def extract_layout_from_coco(coco_data: dict, source_dir: Path) -> list[dict[str, Any]]:
    """Extract layout metadata from COCO format annotation."""
    layouts = []
    
    for image_info in coco_data.get("images", []):
        image_id = image_info["id"]
        image_path = source_dir / image_info["file_name"]
        
        if not image_path.exists():
            continue
        
        # Read image to get dimensions
        img = cv2.imread(str(image_path))
        if img is None:
            continue
        
        height, width = img.shape[:2]
        aspect_ratio = width / height if height > 0 else 1.0
        
        # Extract bounding boxes and labels
        field_boxes = []
        for annotation in coco_data.get("annotations", []):
            if annotation["image_id"] != image_id:
                continue
            
            bbox = annotation["bbox"]  # [x, y, width, height]
            label = annotation.get("category_id", 0)
            
            # Convert COCO format to relative coordinates
            x, y, w, h = bbox
            field_boxes.append({
                "label": str(label),
                "x_min": round(x / width, 6),
                "y_min": round(y / height, 6),
                "x_max": round((x + w) / width, 6),
                "y_max": round((y + h) / height, 6),
                "width": round(w / width, 6),
                "height": round(h / height, 6),
                "font_size_estimate": round(h / height * 0.05, 4)
            })
        
        # Compute background color stats
        margin = int(min(width, height) * 0.1)
        corners = [
            img[0:margin, 0:margin],
            img[0:margin, width-margin:width],
            img[height-margin:height, 0:margin],
            img[height-margin:height, width-margin:width]
        ]
        bg_colors = []
        for corner in corners:
            if corner.size > 0:
                avg = np.mean(corner, axis=(0, 1))
                bg_colors.append(avg.tolist())
        
        layout = {
            "aspect_ratio": round(aspect_ratio, 4),
            "field_boxes": field_boxes,
            "background_color_stats": {
                "mean": np.mean(bg_colors, axis=0).astype(int).tolist() if bg_colors else [255, 255, 255],
                "std": np.std(bg_colors, axis=0).astype(int).tolist() if bg_colors else [0, 0, 0]
            },
            "source_image": image_info.get("file_name", "unknown"),
            "original_dimensions": {"width": width, "height": height}
        }
        
        layouts.append(layout)
    
    return layouts


def extract_layout_from_yolo(label_dir: Path, image_dir: Path) -> list[dict[str, Any]]:
    """Extract layout metadata from YOLO format annotations."""
    layouts = []
    
    for label_file in label_dir.glob("*.txt"):
        image_file = image_dir / label_file.stem
        for ext in [".jpg", ".jpeg", ".png"]:
            if (image_file.with_suffix(ext)).exists():
                image_file = image_file.with_suffix(ext)
                break
        else:
            continue
        
        img = cv2.imread(str(image_file))
        if img is None:
            continue
        
        height, width = img.shape[:2]
        aspect_ratio = width / height if height > 0 else 1.0
        
        field_boxes = []
        with open(label_file) as f:
            for line in f:
                parts = line.strip().split()
                if len(parts) < 5:
                    continue
                
                class_id, x_center, y_center, box_width, box_height = parts[:5]
                
                field_boxes.append({
                    "label": class_id,
                    "x_min": round(float(x_center) - float(box_width) / 2, 6),
                    "y_min": round(float(y_center) - float(box_height) / 2, 6),
                    "x_max": round(float(x_center) + float(box_width) / 2, 6),
                    "y_max": round(float(y_center) + float(box_height) / 2, 6),
                    "width": round(float(box_width), 6),
                    "height": round(float(box_height), 6),
                    "font_size_estimate": round(float(box_height), 4)
                })
        
        # Background color
        margin = int(min(width, height) * 0.1)
        corners = [
            img[0:margin, 0:margin],
            img[0:margin, width-margin:width],
            img[height-margin:height, 0:margin],
            img[height-margin:height, width-margin:width]
        ]
        bg_colors = []
        for corner in corners:
            if corner.size > 0:
                avg = np.mean(corner, axis=(0, 1))
                bg_colors.append(avg.tolist())
        
        layout = {
            "aspect_ratio": round(aspect_ratio, 4),
            "field_boxes": field_boxes,
            "background_color_stats": {
                "mean": np.mean(bg_colors, axis=0).astype(int).tolist() if bg_colors else [255, 255, 255],
                "std": np.std(bg_colors, axis=0).astype(int).tolist() if bg_colors else [0, 0, 0]
            },
            "source_image": image_file.name,
            "original_dimensions": {"width": width, "height": height}
        }
        
        layouts.append(layout)
    
    return layouts


def detect_format(source_dir: Path) -> str:
    """Detect annotation format in source directory."""
    files = list(source_dir.glob("*"))
    
    if any(f.suffix == ".json" for f in files):
        json_files = [f for f in files if f.suffix == ".json"]
        for jf in json_files:
            try:
                with open(jf) as f:
                    data = json.load(f)
                    if "images" in data and "annotations" in data:
                        return "coco"
            except json.JSONDecodeError:
                continue
    
    if any(f.suffix == ".txt" for f in files):
        txt_files = list(source_dir.glob("*.txt"))
        if txt_files:
            sample = txt_files[0].read_text()
            lines = sample.strip().split("\n")
            if all(len(line.strip().split()) >= 5 for line in lines if line.strip()):
                return "yolo"
    
    return "unknown"


def main():
    parser = argparse.ArgumentParser(description="Extract layout metadata from annotated document images")
    parser.add_argument("source_dir", type=str, help="Directory containing annotated images")
    parser.add_argument("--output", "-o", type=str, default="layouts", help="Output directory for layout JSONs")
    parser.add_argument("--doc-type", "-t", type=str, required=True, 
                       choices=["aadhaar", "pan", "driving_licence", "voter_id", "passport"],
                       help="Document type being extracted")
    
    args = parser.parse_args()
    
    source_dir = Path(args.source_dir).resolve()
    if not source_dir.exists():
        print(f"Error: Source directory {source_dir} does not exist", file=sys.stderr)
        sys.exit(1)
    
    if not check_source_license(source_dir):
        print("Error: Cannot proceed without SOURCE_LICENSE.txt", file=sys.stderr)
        sys.exit(1)
    
    fmt = detect_format(source_dir)
    print(f"Detected annotation format: {fmt}")
    
    if fmt == "unknown":
        print("Error: Could not detect annotation format (expected COCO or YOLO)", file=sys.stderr)
        sys.exit(1)
    
    if fmt == "coco":
        coco_files = list(source_dir.glob("*.json"))
        if not coco_files:
            print("Error: No JSON files found for COCO format", file=sys.stderr)
            sys.exit(1)
        
        with open(coco_files[0]) as f:
            coco_data = json.load(f)
        
        layouts = extract_layout_from_coco(coco_data, source_dir)
    else:
        label_dir = source_dir
        image_dir = source_dir
        for subdir in ["images", "images/train", "images/val"]:
            test_dir = source_dir / subdir
            if test_dir.exists() and list(test_dir.glob("*.[jp][pn]g")):
                image_dir = test_dir
                break
        
        layouts = extract_layout_from_yolo(label_dir, image_dir)
    
    output_dir = Path(args.output) / args.doc_type
    output_dir.mkdir(parents=True, exist_ok=True)
    
    for i, layout in enumerate(layouts):
        variant_id = f"variant_{i:03d}"
        output_file = output_dir / f"{variant_id}.json"
        with open(output_file, "w") as f:
            json.dump(layout, f, indent=2)
        print(f"Saved {output_file}")
    
    print(f"\nExtracted {len(layouts)} layouts to {output_dir}")


if __name__ == "__main__":
    main()