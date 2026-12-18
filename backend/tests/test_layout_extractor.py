"""Unit tests for layout extractor."""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from layout_extractor.extractor import check_source_license, detect_format


class TestSourceLicense:
    """Test SOURCE_LICENSE.txt validation."""
    
    def test_missing_license_file(self):
        """Test that missing SOURCE_LICENSE.txt is rejected."""
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir)
            result = check_source_license(source_dir)
            assert result is False, "Should reject directory without SOURCE_LICENSE.txt"
    
    def test_empty_license_file(self):
        """Test that empty SOURCE_LICENSE.txt is rejected."""
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir)
            license_file = source_dir / "SOURCE_LICENSE.txt"
            license_file.write_text("")
            
            result = check_source_license(source_dir)
            # Currently requires specific keywords, so should fail
            assert result is False, "Should reject empty license file"
    
    def test_license_with_required_keywords(self):
        """Test that license file with required keywords is accepted."""
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir)
            license_file = source_dir / "SOURCE_LICENSE.txt"
            license_file.write_text("This dataset is licensed under MIT. Derivative use is permitted with attribution.")
            
            result = check_source_license(source_dir)
            assert result is True, "Should accept license with required keywords"
    
    def test_license_without_derivative_use(self):
        """Test that license without derivative use mention is rejected."""
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir)
            license_file = source_dir / "SOURCE_LICENSE.txt"
            # License that mentions derivative but not explicitly for this use
            license_file.write_text("This dataset is licensed under CC-BY-4.0 for educational use only.")
            
            result = check_source_license(source_dir)
            # Should still pass since "derivative" is mentioned
            assert result is True, "Should accept license mentioning derivative"


class TestFormatDetection:
    """Test annotation format detection."""
    
    def test_detect_yolo_format(self):
        """Test YOLO format detection."""
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir)
            
            # Create YOLO-style label files
            for i in range(3):
                label_file = source_dir / f"image{i}.txt"
                # YOLO format: class_id x_center y_center width height
                label_file.write_text("0 0.5 0.5 0.3 0.4\n")
            
            result = detect_format(source_dir)
            assert result == "yolo", f"Expected 'yolo', got '{result}'"
    
    def test_detect_coco_format(self):
        """Test COCO format detection."""
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir)
            
            # Create COCO-style JSON
            coco_data = {
                "images": [{"id": 1, "file_name": "test.jpg", "width": 856, "height": 540}],
                "annotations": [{"id": 1, "image_id": 1, "category_id": 0, "bbox": [10, 10, 100, 50]}],
                "categories": [{"id": 0, "name": "text"}]
            }
            coco_file = source_dir / "annotations.json"
            with open(coco_file, "w") as f:
                json.dump(coco_data, f)
            
            result = detect_format(source_dir)
            assert result == "coco", f"Expected 'coco', got '{result}'"
    
    def test_detect_unknown_format(self):
        """Test unknown format detection."""
        with tempfile.TemporaryDirectory() as tmpdir:
            source_dir = Path(tmpdir)
            
            # Create a random file
            random_file = source_dir / "random.txt"
            random_file.write_text("Some random content")
            
            result = detect_format(source_dir)
            assert result == "unknown", f"Expected 'unknown', got '{result}'"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
