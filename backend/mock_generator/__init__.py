"""Mock document generator for synthetic ID document images."""

import hashlib
import json
import random
import string
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Optional

from PIL import Image, ImageDraw, ImageFont

try:
    from faker import Faker
except ImportError:
    Faker = None

# Reserved/test ID ranges that cannot overlap with real issuance
# Format: prefix + sequential number within reserved range
RESERVED_RANGES = {
    "aadhaar": {
        "prefix": "9999",  # Starts with 9999 - outside normal issuance range
        "format": "9999 XXX XXXX",
        "length": 12
    },
    "pan": {
        "prefix": "TEST",  # PANs starting with TEST are reserved
        "format": "XXXXXNXXXX",
        "length": 10
    },
    "driving_licence": {
        "prefix": "DL-99",  # State code 99 is unallocated
        "format": "XX-99-XXXX-XXXXXXX",
        "length": 16
    },
    "voter_id": {
        "prefix": "XXX9999999",  # EPIC with unallocated prefix
        "format": "XXXNNNNNN",
        "length": 10
    },
    "passport": {
        "prefix": "P0000000",  # Passport numbers starting with P0
        "format": "PXXXXXXXX",
        "length": 8
    }
}

# Common Indian document fields by type
DOCUMENT_FIELDS = {
    "aadhaar": [
        {"name": "name", "label": "Name", "type": "text"},
        {"name": "dob", "label": "Date of Birth", "type": "date", "format": "YYYY-MM-DD"},
        {"name": "gender", "label": "Gender", "type": "text", "options": ["Male", "Female", "Other"]},
        {"name": "father_husband_name", "label": "Father/Husband Name", "type": "text"},
        {"name": "address", "label": "Address", "type": "text"},
        {"name": "uid_number", "label": "UID Number", "type": "id", "id_type": "aadhaar"}
    ],
    "pan": [
        {"name": "name", "label": "Name", "type": "text"},
        {"name": "father_name", "label": "Father's Name", "type": "text"},
        {"name": "dob", "label": "Date of Birth", "type": "date", "format": "DD-MM-YYYY"},
        {"name": "pan_number", "label": "PAN Number", "type": "id", "id_type": "pan"}
    ],
    "driving_licence": [
        {"name": "name", "label": "Name", "type": "text"},
        {"name": "dob", "label": "Date of Birth", "type": "date", "format": "DD-MM-YYYY"},
        {"name": "address", "label": "Address", "type": "text"},
        {"name": "dl_number", "label": "DL Number", "type": "id", "id_type": "driving_licence"},
        {"name": "vehicle_class", "label": "Class of Vehicle", "type": "text", "multi": True}
    ],
    "voter_id": [
        {"name": "name", "label": "Name", "type": "text"},
        {"name": "relative_name", "label": "Father/Husband Name", "type": "text"},
        {"name": "dob", "label": "Date of Birth", "type": "date", "format": "DD-MM-YYYY"},
        {"name": "epic_number", "label": "EPIC Number", "type": "id", "id_type": "voter_id"},
        {"name": "constituency", "label": "Assembly Constituency", "type": "text"}
    ],
    "passport": [
        {"name": "name", "label": "Name", "type": "text"},
        {"name": "father_name", "label": "Father's Name", "type": "text"},
        {"name": "dob", "label": "Date of Birth", "type": "date", "format": "DD-MM-YYYY"},
        {"name": "passport_number", "label": "Passport Number", "type": "id", "id_type": "passport"},
        {"name": "place_of_birth", "label": "Place of Birth", "type": "text"},
        {"name": "issue_date", "label": "Date of Issue", "type": "date", "format": "DD-MM-YYYY"},
        {"name": "expiry_date", "label": "Date of Expiry", "type": "date", "format": "DD-MM-YYYY"}
    ]
}


def generate_test_id(doc_type: str, index: int = 0) -> str:
    """Generate a test ID that passes format validation but is in reserved range."""
    config = RESERVED_RANGES[doc_type]
    prefix = config["prefix"]
    
    if doc_type == "aadhaar":
        # Generate 12-digit number: 9999 + 8 sequential digits
        suffix = str(index).zfill(8)
        return f"{prefix} {suffix[:4]} {suffix[4:]}"
    
    elif doc_type == "pan":
        # Format: 5 letters + 4 digits + 1 letter
        suffix = str(index).zfill(5)
        first = "TESTA"
        middle = suffix[:4]
        last = string.ascii_uppercase[index % 26]
        return f"{first}{middle}{last}"
    
    elif doc_type == "driving_licence":
        # State code 99 is unallocated
        suffix = str(index).zfill(11)
        return f"DL-99-{suffix[:4]}-{suffix[4:]}"
    
    elif doc_type == "voter_id":
        # EPIC: 3 letters + 7 digits
        suffix = str(index).zfill(7)
        return f"{string.ascii_uppercase[index % 26]}{string.ascii_uppercase[(index//26) % 26]}{string.ascii_uppercase[(index//676) % 26]}{suffix}"
    
    elif doc_type == "passport":
        # P + 7 digits
        suffix = str(index).zfill(7)
        return f"P{suffix}"
    
    raise ValueError(f"Unknown document type: {doc_type}")


def generate_synthetic_name(faker: Optional[Any] = None, index: int = 0) -> str:
    """Generate a synthetic Indian name."""
    if faker:
        return faker.name()
    
    # Use deterministic names based on index to ensure uniqueness
    first_names = ["Aarav", "Vivaan", "Aditya", "Sai", "Ananya", "Khushi", "Vihaan", "Saransh"]
    last_names = ["Sharma", "Verma", "Gupta", "Patel", "Singh", "Kumar", "Reddy", "Choudhary"]
    
    return f"{first_names[index % len(first_names)]} {last_names[(index // 8) % len(last_names)]}"


def generate_synthetic_address(faker: Optional[Any] = None, index: int = 0) -> str:
    """Generate a synthetic Indian address."""
    if faker:
        return faker.address()
    
    cities = ["New Delhi", "Mumbai", "Bengaluru", "Hyderabad", "Chennai", "Kolkata"]
    streets = ["Main Road", "Gandhi Nagar", "Station Road", "Market Yard", "University Road"]
    
    return f"{random.randint(1, 999)}, {streets[index % len(streets)]}, {cities[index % len(cities)]} - {100000 + index}"


def procedural_gradient(width: int, height: int, color1: tuple = None, color2: tuple = None) -> Image.Image:
    """Generate a procedural background gradient."""
    if color1 is None:
        color1 = (200, 220, 255)
    if color2 is None:
        color2 = (255, 255, 255)
    
    img = Image.new("RGB", (width, height), color1)
    draw = ImageDraw.Draw(img)
    
    # Linear gradient
    for y in range(height):
        ratio = y / height
        r = int(color1[0] * (1 - ratio) + color2[0] * ratio)
        g = int(color1[1] * (1 - ratio) + color2[1] * ratio)
        b = int(color1[2] * (1 - ratio) + color2[2] * ratio)
        draw.line([(0, y), (width, y)], fill=(r, g, b))
    
    return img


def procedural_noise(width: int, height: int, density: float = 0.1) -> Image.Image:
    """Generate procedural noise pattern for security background."""
    img = Image.new("RGBA", (width, height), (255, 255, 255, 0))
    draw = ImageDraw.Draw(img)
    
    for _ in range(int(width * height * density)):
        x = random.randint(0, width - 1)
        y = random.randint(0, height - 1)
        size = random.randint(1, 3)
        color = (
            random.randint(200, 255),
            random.randint(200, 255),
            random.randint(240, 255),
            random.randint(50, 150)
        )
        draw.ellipse([x, y, x + size, y + size], fill=color)
    
    return img


def render_document(
    doc_type: str,
    layout: dict[str, Any],
    values: dict[str, str],
    output_path: Path,
    width: int = 856,
    height: int = 540,
    dpi: int = 300
) -> tuple[Image.Image, dict[str, Any]]:
    """Render a synthetic document image with the given values."""
    
    # Create background
    bg = procedural_gradient(width, height)
    
    # Add noise pattern
    noise = procedural_noise(width, height, density=0.05)
    bg.paste(noise, (0, 0), noise)
    
    draw = ImageDraw.Draw(bg)
    
    # Get field boxes from layout
    field_boxes = layout.get("field_boxes", [])
    
    # Font sizes (simulating real document fonts)
    base_font_size = int(height * 0.025)
    
    rendered_boxes = []
    
    for i, field_box in enumerate(field_boxes):
        x_min = int(field_box["x_min"] * width)
        y_min = int(field_box["y_min"] * height)
        box_width = int(field_box["width"] * width)
        box_height = int(field_box["height"] * height)
        label = field_box["label"]
        
        # Find corresponding value
        field_name = None
        for key, val in values.items():
            if key.lower() in label.lower() or label.lower() in key.lower():
                field_name = key
                break
        
        if field_name is None:
            continue
        
        value = values.get(field_name, "")
        
        # Draw field label
        label_y = y_min + int(box_height * 0.15)
        font = ImageFont.load_default()
        
        # Draw field value
        value_y = y_min + int(box_height * 0.5)
        draw.text((x_min + 2, value_y), str(value)[:30], fill=(0, 0, 0), font=font)
        
        # Record rendered field for ground truth
        rendered_boxes.append({
            "label": label,
            "field": field_name,
            "x_min": round(x_min / width, 6),
            "y_min": round(y_min / height, 6),
            "x_max": round((x_min + box_width) / width, 6),
            "y_max": round((y_min + box_height) / height, 6)
        })
    
    # Add document type watermark
    draw.text((width // 2 - 100, height - 30), doc_type.upper(), fill=(128, 128, 128, 128), font=font)
    
    # Save image
    bg.save(output_path, dpi=(dpi, dpi))
    
    ground_truth = {
        "doc_type": doc_type,
        "values": values,
        "fields": rendered_boxes,
        "generated_at": datetime.now().isoformat()
    }
    
    return bg, ground_truth


def generate_mock_document(
    doc_type: str,
    layout_path: Optional[Path] = None,
    variant_id: Optional[str] = None,
    seed: Optional[int] = None,
    output_dir: Path = Path("output/synthetic_dataset"),
    index: int = 0
) -> tuple[Path, Path]:
    """Generate a complete synthetic document with image and ground truth."""
    
    if seed is not None:
        random.seed(seed)
    
    # Load layout
    if layout_path is None:
        # Use default layout
        layout = {
            "aspect_ratio": round(856 / 540, 4),
            "field_boxes": [
                {"label": "Name", "x_min": 0.1, "y_min": 0.1, "width": 0.8, "height": 0.08},
                {"label": "DOB", "x_min": 0.1, "y_min": 0.2, "width": 0.3, "height": 0.08},
                {"label": "Gender", "x_min": 0.5, "y_min": 0.2, "width": 0.3, "height": 0.08},
            ]
        }
    else:
        with open(layout_path) as f:
            layout = json.load(f)
    
    if variant_id is None:
        variant_id = "default"
    
    # Generate field values
    faker = Faker() if Faker else None
    values = {}
    
    for field in DOCUMENT_FIELDS[doc_type]:
        name = field["name"]
        field_type = field["type"]
        
        if field_type == "id":
            id_type = field.get("id_type", doc_type)
            values[name] = generate_test_id(id_type, index)
        elif field_type == "text":
            if name in ["name"]:
                values[name] = generate_synthetic_name(faker, index)
            elif name in ["address"]:
                values[name] = generate_synthetic_address(faker, index)
            elif name in ["gender"]:
                values[name] = random.choice(field.get("options", ["Male", "Female"]))
            else:
                values[name] = generate_synthetic_name(faker, index)
        elif field_type == "date":
            # Generate a date within valid range
            start_date = datetime(1950, 1, 1)
            end_date = datetime(2005, 12, 31)
            random_date = start_date + timedelta(days=random.randint(0, (end_date - start_date).days))
            fmt = field.get("format", "YYYY-MM-DD")
            values[name] = random_date.strftime("%d-%m-%Y")
    
    # Create output directory
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # Generate filename
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{doc_type}_{variant_id}_{timestamp}_{random.randint(1000, 9999)}"
    
    # Render document
    image_path = output_dir / f"{filename}.png"
    _, ground_truth = render_document(doc_type, layout, values, image_path)
    
    # Save ground truth
    gt_path = output_dir / f"{filename}_gt.json"
    with open(gt_path, "w") as f:
        json.dump(ground_truth, f, indent=2)
    
    return image_path, gt_path


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(description="Generate synthetic document images")
    parser.add_argument("--doc-type", "-t", type=str, required=True,
                       choices=["aadhaar", "pan", "driving_licence", "voter_id", "passport"],
                       help="Document type to generate")
    parser.add_argument("--layout", "-l", type=str, help="Path to layout JSON file")
    parser.add_argument("--count", "-c", type=int, default=1, help="Number of documents to generate")
    parser.add_argument("--output-dir", "-o", type=str, default="output/synthetic_dataset",
                       help="Output directory")
    
    args = parser.parse_args()
    
    output_dir = Path(args.output_dir)
    
    for i in range(args.count):
        image_path, gt_path = generate_mock_document(
            doc_type=args.doc_type,
            layout_path=Path(args.layout) if args.layout else None,
            seed=i,
            output_dir=output_dir
        )
        print(f"Generated {image_path}")
        print(f"Ground truth: {gt_path}")
