"""Pin the Kazakhstan year spacing repair to the reviewed official source."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import fused_copy_artifacts, unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class KazakhstanJoinedYearCopyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = json.loads((ROOT / "data/government_corrections.d/"
            "2026-12-11-kazakhstan-year-spacing.json").read_text())[0]

    def item(self):
        r = self.review
        return {"id": r["id"], "country_code": "KZ",
                "classification_status": "provisional",
                "english_summary": r["copy_before"]["english_summary"],
                "source_text_chars": r["saved_source_text_chars"],
                "translated_text_chars": r["reviewed_identity"]["translated_text_chars"],
                "topics": ["artificial_intelligence"],
                "ai_announcement": {"status": "included"},
                **{k: r["reviewed_identity"][k] for k in ("url", "title", "published_at")}}

    def test_exact_record_repaired_without_relabeling(self):
        before = self.item()
        self.assertEqual(source_evidence_fingerprint(before),
                         self.review["source_evidence_fingerprint"])
        self.assertEqual(fused_copy_artifacts("in 2027", {
            "english_summary": before["english_summary"]})[0]["artifact"], "in2027")
        after = copy.deepcopy(before)
        self.assertEqual(apply_confirmed_corrections([after], [self.review]),
                         ([before["id"]], []))
        self.assertEqual(after["english_summary"], self.review["english_summary"])
        self.assertEqual({k for k in after if after[k] != before[k]},
                         {"english_summary"})
        self.assertFalse(unsupported_copy_artifacts("in 2027", {
            "english_summary": after["english_summary"]}))

    def test_changed_source_or_signed_review_holds(self):
        for mutation in ({"source_text_chars": 1}, {"human_reviewed": True},
                         {"source_revision_pending": True},
                         {"english_summary": "An unrelated later summary."}):
            with self.subTest(mutation=mutation):
                before = self.item()
                before.update(mutation)
                after = copy.deepcopy(before)
                self.assertEqual(apply_confirmed_corrections([after], [self.review]),
                                 ([], [before["id"]]))
                self.assertEqual(after, before)

    def test_literal_source_token_is_preserved(self):
        self.assertFalse(fused_copy_artifacts("The publisher prints in2027.",
            {"english_summary": "The publisher prints in2027."}))


if __name__ == "__main__":
    unittest.main()
