"""A fellow's prior AI credentials are not a government AI announcement."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from collect_government_news import ModelOutputError, validate_ai_announcement_output
from government_copy_contract import ai_quote_only_credential
from government_reviews import apply_confirmed_corrections


class WhiteHouseFellowsCredentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.correction = json.loads((ROOT / "data/government_corrections.d/"
            "2026-12-12-us-white-house-fellows-ai-credential.json").read_text())[0]
        cls.source = cls.correction["reviewed_source_text"]
        cls.row = {
            "id": cls.correction["id"],
            "url": cls.correction["source_url"],
            "title": "White House Appoints 2026-2027 Class of White House Fellows",
            "published_at": "2026-10-20T21:30:00+00:00",
            "source_text_chars": len(cls.source),
            "translated_text_chars": 14847,
            "classification_status": "provisional",
            "topics": [],
            "ai_announcement": cls.correction["ai_announcement_before"],
        }

    def test_prior_patents_are_held_as_sole_evidence(self):
        quote = self.correction["ai_announcement_before"]["evidence_quote"]
        self.assertTrue(ai_quote_only_credential(self.source, quote))
        answer = {"substantive": True, **{
            field: self.correction["ai_announcement_before"][field]
            for field in ("evidence_quote", "headline", "summary")}}
        with self.assertRaisesRegex(ModelOutputError,
                                    "ai_announcement_evidence_only_personnel_credential"):
            validate_ai_announcement_output(self.source, answer)
        self.assertFalse(ai_quote_only_credential(
            self.source + " The Government will deploy an AI service.",
            "The Government will deploy an AI service."))

    def test_exact_source_review_withdraws_only_ai_feed(self):
        for public in (False, True):
            row = copy.deepcopy(self.row)
            applied, stale = apply_confirmed_corrections([row], [self.correction],
                                                          public=public)
            self.assertEqual((applied, stale), ([row["id"]], []))
            self.assertEqual(row["ai_announcement"],
                             {"status": "excluded", "reason": "personnel_expertise_only"})
            self.assertEqual(row["topics"], [])
            self.assertEqual(row["classification_status"], "provisional")
            self.assertEqual(apply_confirmed_corrections([row], [self.correction],
                                                          public=public), ([row["id"]], []))

    def test_changed_source_and_human_review_are_held(self):
        changed = copy.deepcopy(self.row)
        changed["source_text_chars"] += 1
        self.assertEqual(apply_confirmed_corrections([changed], [self.correction]),
                         ([], [changed["id"]]))
        approved = copy.deepcopy(self.row)
        approved["human_reviewed"] = True
        self.assertEqual(apply_confirmed_corrections([approved], [self.correction]),
                         ([], [approved["id"]]))


if __name__ == "__main__":
    unittest.main()
