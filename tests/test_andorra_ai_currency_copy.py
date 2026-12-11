"""Keep the Andorran AI copy repair tied to its complete official source."""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import fused_copy_artifacts, unsupported_copy_artifacts
from government_reviews import (apply_confirmed_corrections, public_government_item,
                                source_evidence_fingerprint)
from collect_government_news import ModelOutputError, validate_ai_announcement_output


class AndorraAICurrencyCopyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = json.loads((ROOT / "data/government_corrections.d/"
                                 "2026-12-11-andorra-ai-currency-copy.json").read_text())[0]

    def item(self):
        review = self.review
        return {
            "id": review["id"],
            "country_code": "AD",
            "classification_status": "needs_review",
            "classification_error": "unsupported_generated_copy_artifact",
            "ai_announcement_attempt": {"status": "completed"},
            "ai_announcement": copy.deepcopy(review["ai_announcement_before"]),
            "text": review["reviewed_source_text"],
            **{key: review["reviewed_identity"][key]
               for key in ("url", "title", "published_at")},
        }

    def test_exact_source_and_bounded_copy_repair(self):
        review = self.review
        source = review["reviewed_source_text"]
        self.assertEqual(len(source), review["reviewed_identity"]["source_text_chars"])
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(),
                         review["reviewed_source_sha256"])
        self.assertIn("un cop portat a terme el projecte", source)
        self.assertIn("plataforma tecnològica", source)
        self.assertEqual(source_evidence_fingerprint(self.item()),
                         review["source_evidence_fingerprint"])
        before = self.item()
        old_copy = before["ai_announcement"]["summary"]
        self.assertTrue(unsupported_copy_artifacts(source, {
            "short_english_summary": old_copy}))
        self.assertTrue(fused_copy_artifacts(source, {
            "ai_announcement.summary": old_copy}))
        after = copy.deepcopy(before)
        self.assertEqual(apply_confirmed_corrections([after], [review]),
                         ([before["id"]], []))
        self.assertEqual({key for key in after if after[key] != before[key]},
                         {"ai_announcement"})
        self.assertEqual(after["ai_announcement"], review["ai_announcement"])
        self.assertFalse(unsupported_copy_artifacts(source, {
            "short_english_summary": after["ai_announcement"]["summary"]}))
        self.assertEqual(apply_confirmed_corrections([after], [review]),
                         ([before["id"]], []))

    def test_public_export_repair_changes_only_the_announcement(self):
        before = public_government_item(self.item())
        after = copy.deepcopy(before)
        self.assertEqual(apply_confirmed_corrections([after], [self.review],
                                                     public=True),
                         ([before["id"]], []))
        self.assertEqual({key for key in after if after[key] != before[key]},
                         {"ai_announcement"})
        self.assertEqual(after["ai_announcement"], self.review["ai_announcement"])

    def test_changed_source_or_protected_decision_holds(self):
        for mutation in (
            {"human_reviewed": True},
            {"text": "A later publisher revision."},
            {"source_revision_pending": True, "source_revision_sha256": "f" * 64},
            {"ai_announcement_attempt": {"status": "failed"}},
            {"ai_announcement": {**self.item()["ai_announcement"],
                                 "summary": "A different decision."}},
        ):
            with self.subTest(mutation=mutation):
                original = self.item()
                original.update(mutation)
                held = copy.deepcopy(original)
                self.assertEqual(apply_confirmed_corrections([held], [self.review]),
                                 ([], [original["id"]]))
                self.assertEqual(held, original)

    def test_literal_source_currency_is_not_malformed(self):
        literal = "The notice prints an€800,000incentiveisconditionaloncompletion."
        self.assertFalse(unsupported_copy_artifacts(literal, {
            "short_english_summary": literal}))

    def test_future_ai_decision_holds_the_observed_currency_fusion(self):
        review = self.review
        before = review["ai_announcement_before"]
        with self.assertRaisesRegex(ModelOutputError,
                                    "ai_announcement_unsupported_copy"):
            validate_ai_announcement_output(review["reviewed_source_text"], {
                "substantive": True,
                "evidence_quote": before["evidence_quote"],
                "headline": before["headline"],
                "summary": before["summary"],
            })


if __name__ == "__main__":
    unittest.main()
