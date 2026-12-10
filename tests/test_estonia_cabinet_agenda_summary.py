"""Keep the 10 December Cabinet agenda's reviewed summary tied to the official source."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class EstoniaCabinetAgendaSummaryTests(unittest.TestCase):
    def setUp(self):
        self.review = json.loads((ROOT / "data/government_corrections.d/2026-12-10-estonia-cabinet-agenda-summary.json").read_text())[0]
        self.item = {
            **self.review["reviewed_identity"],
            "id": self.review["id"],
            "classification_status": "provisional",
            "english_summary": self.review["copy_before"]["english_summary"],
            "topics": ["sovereignty_borders", "military_defence", "artificial_intelligence", "cyber", "diplomacy_alliances"],
            "ai_announcement": {"status": "included", "headline": "Estonian Cabinet to receive briefing on AI development risks"},
        }

    def test_source_bound_copy_preserves_labels_and_announcement(self):
        self.assertEqual(source_evidence_fingerprint(self.item), self.review["source_evidence_fingerprint"])
        before = copy.deepcopy(self.item)
        self.assertEqual(apply_confirmed_corrections([self.item], [self.review]), ([before["id"]], []))
        self.assertIn("risks related to AI development and cryptography", self.item["english_summary"])
        self.assertIn("2027 cap on fixed-term residence permits", self.item["english_summary"])
        self.assertNotIn("risks to digital services", self.item["english_summary"])
        self.assertLessEqual(len(self.item["english_summary"].split()), 45)
        self.assertEqual(self.item["topics"], before["topics"])
        self.assertEqual(self.item["ai_announcement"], before["ai_announcement"])
        self.assertEqual(apply_confirmed_corrections([self.item], [self.review]), ([before["id"]], []))

    def test_different_source_or_signed_review_is_held(self):
        for change in ({"title": "Different agenda"}, {"human_reviewed": True}):
            with self.subTest(change=change):
                candidate = {**self.item, **change}
                self.assertEqual(apply_confirmed_corrections([candidate], [self.review]), ([], [self.item["id"]]))
                self.assertEqual(candidate["english_summary"], self.review["copy_before"]["english_summary"])


if __name__ == "__main__":
    unittest.main()
