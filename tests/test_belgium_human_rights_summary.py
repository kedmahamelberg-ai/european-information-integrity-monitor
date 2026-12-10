"""Preserve the complete Belgian funding commitments in bounded public copy."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class BelgiumHumanRightsSummaryTests(unittest.TestCase):
    def setUp(self):
        self.review = json.loads((ROOT / "data/government_corrections.d/2026-12-10-belgium-human-rights-summary.json").read_text())[0]
        self.item = {
            **self.review["reviewed_identity"],
            "id": self.review["id"],
            "classification_status": "provisional",
            "english_summary": self.review["copy_before"]["english_summary"],
            "topics": ["political_institutions", "diplomacy_alliances"],
            "ai_announcement": {"status": "excluded", "reason": "no_explicit_ai_reference"},
        }

    def test_existing_malformed_possessive_is_held_even_if_punctuated(self):
        self.assertTrue(unsupported_copy_artifacts("A Dutch official release.",
                                                   {"english_summary": self.item["english_summary"]}))
        self.assertFalse(unsupported_copy_artifacts("A Dutch official release.",
                                                    {"english_summary": self.review["english_summary"]}))
        self.assertFalse(unsupported_copy_artifacts("The Council of Europe’s.",
                                                    {"english_summary": "The Council of Europe’s."}))

    def test_copy_repair_is_source_bound_and_preserves_classification(self):
        self.assertEqual(source_evidence_fingerprint(self.item), self.review["source_evidence_fingerprint"])
        before = copy.deepcopy(self.item)
        self.assertEqual(apply_confirmed_corrections([self.item], [self.review]), ([before["id"]], []))
        self.assertIn("€200,000 each", self.item["english_summary"])
        self.assertIn("Belgian Fiduciary Fund at the Council of Europe", self.item["english_summary"])
        self.assertLessEqual(len(self.item["english_summary"].split()), 45)
        for field in ("topics", "ai_announcement", "title", "published_at"):
            self.assertEqual(self.item[field], before[field])
        self.assertEqual(apply_confirmed_corrections([self.item], [self.review]), ([before["id"]], []))

    def test_changed_source_or_signed_review_is_held(self):
        for change in ({"title": "Different release"}, {"human_reviewed": True}):
            with self.subTest(change=change):
                candidate = {**self.item, **change}
                self.assertEqual(apply_confirmed_corrections([candidate], [self.review]),
                                 ([], [self.item["id"]]))
                self.assertEqual(candidate["english_summary"], self.review["copy_before"]["english_summary"])


if __name__ == "__main__":
    unittest.main()
