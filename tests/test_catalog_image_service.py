import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.catalog_image_service import listing_decision


def test_listing_waits_for_both_cutout_and_delivery_evidence():
    assert listing_decision(True, True) == "ready_for_listing"
    assert listing_decision(True, False) == "hold_for_review"
    assert listing_decision(False, True) == "hold_for_review"
