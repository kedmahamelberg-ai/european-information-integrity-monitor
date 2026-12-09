"""Source-bound ticker repair for the Canadian agri-food release."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import fused_copy_artifacts, unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections

CORRECTION = json.loads(
    (ROOT / "data/government_corrections.d/2026-12-09-canada-food-fund-ticker.json").read_text()
)[0]


class CanadaFoodFundTickerTests(unittest.TestCase):
    def item(self):
        return {
            "id": CORRECTION["id"],
            **CORRECTION["reviewed_identity"],
            "ticker_message": CORRECTION["copy_before"]["ticker_message"],
            "source_text_sha256": CORRECTION["source_text_sha256"],
            "classification_status": "provisional",
            "topics": ["food_security", "economic_financial_security", "technology_supply_chains"],
            "ai_announcement": {"status": "excluded", "reason": "no_explicit_ai_reference"},
        }

    def test_old_fusion_is_held_without_automatic_rewrite(self):
        before = CORRECTION["copy_before"]["ticker_message"]
        after = CORRECTION["ticker_message"]
        self.assertTrue(unsupported_copy_artifacts("", {"ticker_message": before}))
        self.assertTrue(fused_copy_artifacts("", {"ticker_message": before}))
        self.assertFalse(unsupported_copy_artifacts("", {"ticker_message": after}))
        self.assertFalse(unsupported_copy_artifacts(before, {"ticker_message": before}))

    def test_bounded_repair_preserves_classification_and_signed_reviews(self):
        item = self.item()
        old_topics = copy.deepcopy(item["topics"])
        old_ai = copy.deepcopy(item["ai_announcement"])
        self.assertEqual(apply_confirmed_corrections([item], [CORRECTION]), ([item["id"]], []))
        self.assertEqual(item["ticker_message"], CORRECTION["ticker_message"])
        self.assertEqual(item["topics"], old_topics)
        self.assertEqual(item["ai_announcement"], old_ai)
        self.assertEqual(apply_confirmed_corrections([item], [CORRECTION]), ([item["id"]], []))
        stale = self.item()
        stale["ticker_message"] = "A later separately edited ticker."
        self.assertEqual(apply_confirmed_corrections([stale], [CORRECTION]), ([], [stale["id"]]))
        signed = self.item()
        signed["human_reviewed"] = True
        self.assertEqual(apply_confirmed_corrections([signed], [CORRECTION]), ([], [signed["id"]]))


if __name__ == "__main__":
    unittest.main()
