"""Source-bound repair and recurring guard for the Belgium Guatemala summary."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import unsupported_copy_artifacts, fused_copy_artifacts
from government_reviews import apply_confirmed_corrections

CORRECTION = json.loads((ROOT / "data/government_corrections.d/2026-12-09-belgium-guatemala-summary.json").read_text())[0]
SOURCE_EXCERPT = (
    "In de periode 2022–2026 trekt België 12,5 miljoen euro uit voor projecten "
    "van niet-gouvernementele organisaties in Guatemala."
)


class BelgiumGuatemalaSummaryTests(unittest.TestCase):
    def item(self):
        return {
            "id": CORRECTION["id"],
            **CORRECTION["reviewed_identity"],
            "english_summary": CORRECTION["copy_before"]["english_summary"],
            "source_text_sha256": CORRECTION["source_text_sha256"],
            "classification_status": "provisional",
            "topics": ["political_institutions", "diplomacy_alliances"],
            "ai_announcement": {"status": "excluded", "reason": "no_explicit_ai_reference"},
        }

    def test_observed_garbled_compound_is_held_without_automatic_rewrite(self):
        before = CORRECTION["copy_before"]["english_summary"]
        self.assertIn("Guatemalan-NGO-led-up?", before)
        self.assertTrue(unsupported_copy_artifacts(SOURCE_EXCERPT, {"english_summary": before}))
        self.assertTrue(fused_copy_artifacts(SOURCE_EXCERPT, {"english_summary": before}))
        self.assertFalse(unsupported_copy_artifacts(SOURCE_EXCERPT, {"english_summary": CORRECTION["english_summary"]}))
        self.assertFalse(unsupported_copy_artifacts(before, {"english_summary": before}))

    def test_bounded_correction_is_idempotent_and_preserves_verdict(self):
        item = self.item()
        old_topics = copy.deepcopy(item["topics"])
        old_ai = copy.deepcopy(item["ai_announcement"])
        self.assertEqual(apply_confirmed_corrections([item], [CORRECTION]), ([item["id"]], []))
        self.assertEqual(item["english_summary"], CORRECTION["english_summary"])
        self.assertEqual(item["topics"], old_topics)
        self.assertEqual(item["ai_announcement"], old_ai)
        self.assertEqual(apply_confirmed_corrections([item], [CORRECTION]), ([item["id"]], []))
        stale = self.item()
        stale["english_summary"] = "A later separately edited summary."
        self.assertEqual(apply_confirmed_corrections([stale], [CORRECTION]), ([], [stale["id"]]))
        signed = self.item()
        signed["human_reviewed"] = True
        self.assertEqual(apply_confirmed_corrections([signed], [CORRECTION]), ([], [signed["id"]]))


if __name__ == "__main__":
    unittest.main()
