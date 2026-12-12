"""A general fund's AI sector entry is not an AI-specific announcement."""

import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from collect_government_news import ModelOutputError, validate_ai_announcement_output
from government_copy_contract import ai_quote_only_middle_of_list, ai_quote_names_funded_project
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class CanadaBudgetSectorListTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corrections = [row for row in load_confirmed_corrections(
            ROOT / "data/government_corrections.json")
            if row.get("ai_broad_list_followup") and row["id"] in {
                "1ddd3f507e59b42547e5", "71dbc5de9f701e3ffff5",
                "5f7374ae47822a78e2fd", "ced955e27417bbfd04c4"}]
        cls.public_rows = {row["id"]: row for row in json.loads(
            (ROOT / "tests/fixtures/dec12_canada_budget_ai_public.json").read_text())}

    def row(self, correction):
        row = copy.deepcopy(self.public_rows[correction["id"]])
        followup = correction["ai_broad_list_followup"]
        self.assertEqual(len(followup["reviewed_source_text"]), row["source_text_chars"])
        self.assertEqual(row["ai_announcement"], followup["ai_announcement_before"])
        return row

    def test_sector_list_evidence_is_held_without_project(self):
        for correction in self.corrections:
            with self.subTest(id=correction["id"]):
                followup = correction["ai_broad_list_followup"]
                quote = followup["ai_announcement_before"]["evidence_quote"]
                self.assertTrue(ai_quote_only_middle_of_list(quote))
                self.assertFalse(ai_quote_names_funded_project(quote))
                answer = {"substantive": True, **{
                    key: followup["ai_announcement_before"][key]
                    for key in ("evidence_quote", "headline", "summary")}}
                with self.assertRaisesRegex(ModelOutputError,
                                            "ai_announcement_evidence_only_broad_list"):
                    validate_ai_announcement_output(followup["reviewed_source_text"], answer)
        self.assertFalse(ai_quote_only_middle_of_list(
            "Canada awarded $2 million to Company X for an artificial intelligence project."))

    def test_exact_corrections_preserve_other_labels_and_holds(self):
        for correction in self.corrections:
            with self.subTest(id=correction["id"]):
                row = self.row(correction)
                before_topics = copy.deepcopy(row["topics"])
                self.assertEqual(apply_confirmed_corrections([row], [correction], public=True),
                                 ([row["id"]], []))
                self.assertEqual(row["ai_announcement"], correction["ai_broad_list_followup"]["ai_announcement_after"])
                self.assertEqual(row["topics"], before_topics)
                self.assertEqual(row["classification_status"], "provisional")
                self.assertEqual(apply_confirmed_corrections([row], [correction], public=True),
                                 ([row["id"]], []))
                changed = self.row(correction)
                changed["source_text_chars"] += 1
                self.assertEqual(apply_confirmed_corrections([changed], [correction]),
                                 ([], [changed["id"]]))
                approved = self.row(correction)
                approved["human_reviewed"] = True
                self.assertEqual(apply_confirmed_corrections([approved], [correction]),
                                 ([], [approved["id"]]))


if __name__ == "__main__":
    unittest.main()
