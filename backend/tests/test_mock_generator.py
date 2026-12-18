"""Unit tests for mock document generator."""

import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from mock_generator import (
    RESERVED_RANGES,
    generate_test_id,
    generate_synthetic_name,
    generate_synthetic_address,
    procedural_gradient,
    procedural_noise,
    render_document,
    generate_mock_document
)


class TestIDGeneration:
    """Test ID number generation."""
    
    def test_aadhaar_format(self):
        """Test Aadhaar ID format matches regex."""
        for i in range(10):
            uid = generate_test_id("aadhaar", i)
            # Format: 9999 XXX XXXX
            pattern = r"^9999 \d{4} \d{4}$"
            assert re.match(pattern, uid), f"UID {uid} doesn't match expected pattern"
    
    def test_pan_format(self):
        """Test PAN format matches regex."""
        for i in range(10):
            pan = generate_test_id("pan", i)
            # Format: 5 letters + 4 digits + 1 letter
            pattern = r"^[A-Z]{5}\d{4}[A-Z]{1}$"
            assert re.match(pattern, pan), f"PAN {pan} doesn't match expected pattern"
    
    def test_driving_licence_format(self):
        """Test DL format matches regex."""
        for i in range(10):
            dl = generate_test_id("driving_licence", i)
            # Format: DL-99-XXXX-XXXXXXX (7 digits)
            pattern = r"^DL-99-\d{4}-\d{7}$"
            assert re.match(pattern, dl), f"DL {dl} doesn't match expected pattern"
    
    def test_voter_id_format(self):
        """Test Voter ID (EPIC) format matches regex."""
        for i in range(10):
            epic = generate_test_id("voter_id", i)
            # Format: 3 letters + 7 digits
            pattern = r"^[A-Z]{3}\d{7}$"
            assert re.match(pattern, epic), f"EPIC {epic} doesn't match expected pattern"
    
    def test_passport_format(self):
        """Test Passport format matches regex."""
        for i in range(10):
            passport = generate_test_id("passport", i)
            # Format: P + 7 digits
            pattern = r"^P\d{7}$"
            assert re.match(pattern, passport), f"Passport {passport} doesn't match expected pattern"
    
    def test_ids_are_unique(self):
        """Test that generated IDs are unique within test range."""
        ids = {}
        for doc_type in RESERVED_RANGES.keys():
            ids[doc_type] = set()
            for i in range(100):
                test_id = generate_test_id(doc_type, i)
                assert test_id not in ids[doc_type], f"Duplicate ID for {doc_type}: {test_id}"
                ids[doc_type].add(test_id)
    
    def test_test_ids_outside_real_ranges(self):
        """Test that generated IDs are clearly in test ranges."""
        # Aadhaar starts with 9999 (reserved for testing)
        for i in range(5):
            uid = generate_test_id("aadhaar", i)
            assert uid.startswith("9999"), f"Aadhaar ID should start with 9999: {uid}"
        
        # PAN starts with TEST
        for i in range(5):
            pan = generate_test_id("pan", i)
            assert pan.startswith("TEST"), f"PAN should start with TEST: {pan}"
        
        # DL uses state code 99 (unallocated)
        for i in range(5):
            dl = generate_test_id("driving_licence", i)
            assert "DL-99" in dl, f"DL should use state code 99: {dl}"


class TestSyntheticData:
    """Test synthetic name and address generation."""
    
    def test_synthetic_name_format(self):
        """Test synthetic Indian name format."""
        for _ in range(10):
            name = generate_synthetic_name()
            # Should be "First Last" format
            parts = name.split()
            assert len(parts) >= 2, f"Name should have at least 2 parts: {name}"
    
    def test_synthetic_address_format(self):
        """Test synthetic Indian address format."""
        for _ in range(10):
            address = generate_synthetic_address()
            # Should contain city and pincode
            assert "-" in address, f"Address should contain pincode separator: {address}"
            pincode_match = re.search(r"-\s*(\d{6})", address)
            assert pincode_match, f"Address should contain 6-digit pincode: {address}"


class TestBackgroundGeneration:
    """Test procedural background generation."""
    
    def test_gradient_size(self):
        """Test gradient image size."""
        img = procedural_gradient(856, 540)
        assert img.size == (856, 540), f"Expected (856, 540), got {img.size}"
    
    def test_gradient_rgb(self):
        """Test gradient image mode."""
        img = procedural_gradient(856, 540)
        assert img.mode == "RGB", f"Expected RGB mode, got {img.mode}"
    
    def test_noise_size(self):
        """Test noise image size."""
        img = procedural_noise(856, 540)
        assert img.size == (856, 540), f"Expected (856, 540), got {img.size}"
    
    def test_noise_rgba(self):
        """Test noise image mode."""
        img = procedural_noise(856, 540)
        assert img.mode == "RGBA", f"Expected RGBA mode, got {img.mode}"


class TestDocumentRendering:
    """Test document rendering."""
    
    def test_render_simple_document(self):
        """Test rendering a simple document."""
        layout = {
            "aspect_ratio": 1.5,
            "field_boxes": [
                {"label": "Name", "x_min": 0.1, "y_min": 0.1, "width": 0.8, "height": 0.1},
                {"label": "DOB", "x_min": 0.1, "y_min": 0.25, "width": 0.3, "height": 0.1},
            ]
        }
        
        values = {
            "name": "Test User",
            "dob": "01-01-1990"
        }
        
        with tempfile.TemporaryDirectory() as tmpdir:
            output_path = Path(tmpdir) / "test_document.png"
            img, gt = render_document("aadhaar", layout, values, output_path)
            
            assert img.size == (856, 540), f"Expected (856, 540), got {img.size}"
            assert output_path.exists(), "Output image should be created"
            assert "fields" in gt, "Ground truth should have fields"
            assert len(gt["fields"]) >= 2, "Ground truth should have at least 2 fields"


class TestMockDocumentGeneration:
    """Test full mock document generation."""
    
    def test_generate_document(self):
        """Test generating a complete mock document."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir) / "output"
            image_path, gt_path = generate_mock_document(
                doc_type="aadhaar",
                seed=42,
                output_dir=output_dir
            )
            
            assert image_path.exists(), "Image should be created"
            assert gt_path.exists(), "Ground truth should be created"
            assert image_path.suffix == ".png", "Image should be PNG"
            assert gt_path.suffix == ".json", "Ground truth should be JSON"
            
            # Verify ground truth content
            with open(gt_path) as f:
                gt = json.load(f)
            
            assert gt["doc_type"] == "aadhaar", "Ground truth doc_type should match"
            assert "values" in gt, "Ground truth should have values"
            assert "fields" in gt, "Ground truth should have fields"
    
    def test_multiple_documents_are_unique(self):
        """Test that multiple generated documents have unique IDs when using different indices."""
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir) / "output"
            
            # Track all IDs across documents
            all_ids = set()
            
            for i in range(5):
                _, gt_path = generate_mock_document(
                    doc_type="aadhaar",
                    seed=42,  # Fixed seed for reproducibility
                    output_dir=output_dir,
                    index=i  # Different index for each document
                )
                
                with open(gt_path) as f:
                    gt = json.load(f)
                
                # Check ID number uniqueness (uid_number for Aadhaar)
                uid = gt["values"].get("uid_number")
                if uid:
                    assert uid not in all_ids, f"Duplicate ID: {uid}"
                    all_ids.add(uid)
                
                # Check name uniqueness
                name = gt["values"].get("name")
                if name:
                    assert name not in all_ids, f"Duplicate name: {name}"
                    all_ids.add(name)


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
