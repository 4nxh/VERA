import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[2] / 'backend'))
from modules.checksum_validator import _verhoeff_check_digit, validate_aadhaar, validate_pan

def test_verhoeff_generated_number():
    base = '23456789012'
    number = base + str(_verhoeff_check_digit(base))
    assert validate_aadhaar(number)['checksum_valid']
    assert not validate_aadhaar(number[:-1] + str((int(number[-1]) + 1) % 10))['checksum_valid']

def test_pan_holder_type():
    assert validate_pan('ABCPA1234F')['checksum_valid']
    assert not validate_pan('ABCXA1234F')['checksum_valid']
