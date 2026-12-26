import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import recurring_rank_issues, copy_fact_issues


class RankingTests(unittest.TestCase):
    def test_recognition_is_not_placement(self):
        row = json.loads((ROOT / "data/government_corrections.d/2026-12-26-portugal-ranking.json").read_text())[0]
        source = "segundo ano consecutivo de destaque. Em 2025, tendo liderado o ranking anual"
        self.assertEqual([x["field"] for x in copy_fact_issues(source, row["copy_before"])], ["english_summary"])
        self.assertFalse(copy_fact_issues(source, {k: row[k] for k in row["review_scope"]}))
        self.assertFalse(recurring_rank_issues("Portugal ranked third for a second consecutive year.", row["copy_before"]))
        self.assertFalse(recurring_rank_issues(source, {"english_summary": "Portugal was highlighted for a second consecutive year."}))
        self.assertTrue(recurring_rank_issues("Second consecutive year it has been highlighted. It led the annual ranking last year.",
                                              {"ticker_message": "Portugal ranked third for a second straight year."}))

    def test_pending_revision_blocks_copy_repair(self):
        from government_reviews import apply_confirmed_corrections
        row = json.loads((ROOT / "data/government_corrections.d/2026-12-26-portugal-ranking.json").read_text())[0]
        item = dict(row["reviewed_identity"], **row["copy_before"], id=row["id"],
                    classification_status="provisional", country_code="PT")
        for flag in ("human_reviewed", "source_revision_pending"):
            held = dict(item, **{flag: True})
            self.assertEqual(apply_confirmed_corrections([held], [row]), ([], [row["id"]]))
            self.assertEqual(held["english_summary"], row["copy_before"]["english_summary"])
        self.assertEqual(apply_confirmed_corrections([item], [row]), ([row["id"]], []))
        self.assertEqual(item["english_summary"], row["english_summary"])
