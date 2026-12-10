"""Protect the NFB's original dateline from a later CMS republication date."""

import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class CanadaNfbOriginalDateTests(unittest.TestCase):
    def setUp(self):
        self.review = json.loads((ROOT / "data/government_corrections.d/2026-12-10-canada-nfb-original-date.json").read_text())[0]
        self.item = {
            **self.review["reviewed_identity"],
            **self.review["publication_before"],
            "id": self.review["id"],
            "country_code": "CA",
            "source_text_sha256": self.review["source_text_sha256"],
            "classification_status": "provisional",
            "topics": [],
            "ai_announcement": {"status": "excluded", "reason": "no_explicit_ai_reference"},
        }

    def test_exact_body_and_dateline_repair_only_the_two_dates(self):
        self.assertEqual(len(self.review["reviewed_source_text"]), 3658)
        self.assertEqual(hashlib.sha256(self.review["reviewed_source_text"].encode()).hexdigest(),
                         self.review["reviewed_source_sha256"])
        self.assertEqual(source_evidence_fingerprint(self.item), self.review["source_evidence_fingerprint"])
        before = copy.deepcopy(self.item)
        self.assertEqual(apply_confirmed_corrections([self.item], [self.review]), ([before["id"]], []))
        self.assertEqual({key: self.item[key] for key in self.review["publication_after"]},
                         self.review["publication_after"])
        for field in ("topics", "ai_announcement", "source_text_sha256", "title", "url"):
            self.assertEqual(self.item[field], before[field])
        self.assertEqual(apply_confirmed_corrections([self.item], [self.review]), ([before["id"]], []))

    def test_changed_source_and_signed_review_cannot_be_overwritten(self):
        for change in ({"source_text_sha256": "0" * 64}, {"human_reviewed": True}):
            with self.subTest(change=change):
                candidate = {**self.item, **change}
                self.assertEqual(apply_confirmed_corrections([candidate], [self.review]),
                                 ([], [self.item["id"]]))
                self.assertEqual(candidate["published_date"], self.review["publication_before"]["published_date"])


if __name__ == "__main__":
    unittest.main()
