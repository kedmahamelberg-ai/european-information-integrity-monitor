"""Keep dates intact in source passages and repair one source-pinned legacy quote."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from collect_government_news import topic_source_passages
from government_reviews import apply_confirmed_corrections


class ChinaDateEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repair = json.loads((ROOT / "data/government_corrections.d/"
            "2026-12-09-china-military-date-quote.json").read_text())[0]

    def test_month_day_stays_in_one_passage(self):
        source = self.repair["reviewed_source_text"]
        passages = list(topic_source_passages(source).values())
        self.assertTrue(any("Jan. 1, 2027, serve as the basis" in p
                            for p in passages))
        self.assertFalse(any(p.startswith("1, 2027") for p in passages))
        self.assertTrue(any(p.startswith("The regulations, among others")
                            for p in passages))
        self.assertEqual(" ".join(passages), source)

    def test_quote_repair_is_bounded_and_idempotent(self):
        review = self.repair
        item = {**review["reviewed_identity"], "id": review["id"],
                "classification_status": "provisional",
                "relevance": "related", "topics": ["military_defence"],
                "ai_announcement": {"status": "excluded",
                                    "reason": "no_explicit_ai_reference"},
                **copy.deepcopy(review["metadata_before"]),
                "english_summary": "China issued military strategic-planning regulations."}
        original = copy.deepcopy(item)
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item], [review]),
                             ([review["id"]], []))
        for field in review["review_scope"]:
            self.assertEqual(item[field], review["metadata_after"][field])
        for field in ("relevance", "topics", "ai_announcement",
                      "english_summary", "published_at"):
            self.assertEqual(item[field], original[field])
        stale = copy.deepcopy(original)
        stale["source_text_chars"] += 1
        self.assertEqual(apply_confirmed_corrections([stale], [review]),
                         ([], [review["id"]]))
        self.assertEqual(stale, {**original, "source_text_chars":
                                original["source_text_chars"] + 1})


if __name__ == "__main__":
    unittest.main()
