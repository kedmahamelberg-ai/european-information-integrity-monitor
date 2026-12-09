"""Source-bound repairs and recurring hold for observed December copy fusions."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import fused_copy_artifacts, unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections

CORRECTIONS = json.loads(
    (ROOT / "data/government_corrections.d/2026-12-09-seven-government-summary-artifacts.json").read_text()
)


class GovernmentSummaryArtifactTests(unittest.TestCase):
    def item(self, correction):
        return {
            "id": correction["id"],
            **correction["reviewed_identity"],
            "english_summary": correction["copy_before"]["english_summary"],
            "source_text_sha256": correction["source_text_sha256"],
            "classification_status": "provisional",
            "topics": ["source_test_topic"],
            "ai_announcement": {"status": "excluded", "reason": "no_explicit_ai_reference"},
        }

    def test_old_copy_is_held_without_automatic_rewrite(self):
        self.assertEqual(len(CORRECTIONS), 7)
        for correction in CORRECTIONS:
            with self.subTest(id=correction["id"]):
                before = correction["copy_before"]["english_summary"]
                after = correction["english_summary"]
                self.assertLessEqual(len(after.split()), 45)
                self.assertTrue(unsupported_copy_artifacts("", {"english_summary": before}))
                self.assertTrue(fused_copy_artifacts("", {"english_summary": before}))
                self.assertFalse(unsupported_copy_artifacts("", {"english_summary": after}))
                self.assertFalse(unsupported_copy_artifacts(before, {"english_summary": before}))

    def test_corrections_are_bounded_idempotent_and_stale_safe(self):
        for correction in CORRECTIONS:
            with self.subTest(id=correction["id"]):
                item = self.item(correction)
                topics = copy.deepcopy(item["topics"])
                ai = copy.deepcopy(item["ai_announcement"])
                self.assertEqual(apply_confirmed_corrections([item], [correction]), ([item["id"]], []))
                self.assertEqual(item["english_summary"], correction["english_summary"])
                self.assertEqual(item["topics"], topics)
                self.assertEqual(item["ai_announcement"], ai)
                self.assertEqual(apply_confirmed_corrections([item], [correction]), ([item["id"]], []))
                stale = self.item(correction)
                stale["english_summary"] = "A later separately edited summary."
                self.assertEqual(apply_confirmed_corrections([stale], [correction]), ([], [stale["id"]]))
                signed = self.item(correction)
                signed["human_reviewed"] = True
                self.assertEqual(apply_confirmed_corrections([signed], [correction]), ([], [signed["id"]]))


if __name__ == "__main__":
    unittest.main()
