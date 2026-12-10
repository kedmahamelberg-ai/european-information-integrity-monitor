"""Keep the COSAC copy repair bound to the exact official release."""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class MaltaCosacCopyRepairTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / "data/government_corrections.d/2026-12-10-malta-cosac-copy.json"
        cls.review = json.loads(path.read_text())[0]
        cls.ai_review = cls.review["ai_copy_followup"]

    def item(self):
        review = self.review
        return {
            "id": review["id"],
            "country_code": "MT",
            "classification_status": "provisional",
            "english_summary": review["copy_before"]["english_summary"],
            "ai_announcement": copy.deepcopy(self.ai_review["ai_announcement_before"]),
            "topics": ["cyber", "critical_infrastructure", "artificial_intelligence"],
            **review["reviewed_identity"],
        }

    def test_exact_source_and_both_repaired_fields(self):
        review = self.review
        source = self.ai_review["reviewed_source_text"]
        self.assertEqual(len(source), review["reviewed_current_source_text_chars"])
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(),
                         review["reviewed_current_source_sha256"])
        self.assertIn("During the concluding session", source)
        self.assertIn("EU strategy on AI for the cultural and creative sectors", source)
        self.assertEqual(source_evidence_fingerprint(self.item()),
                         review["source_evidence_fingerprint"])
        old = self.item()
        self.assertTrue(unsupported_copy_artifacts(source, {
            "english_summary": old["english_summary"],
            "short_english_summary": old["ai_announcement"]["summary"],
        }))
        repaired = copy.deepcopy(old)
        self.assertEqual(apply_confirmed_corrections([repaired], [review]),
                         ([old["id"]], []))
        self.assertEqual(repaired["english_summary"], review["english_summary"])
        self.assertEqual(repaired["ai_announcement"], self.ai_review["ai_announcement"])
        self.assertEqual({key for key in repaired if repaired[key] != old[key]},
                         {"english_summary", "ai_announcement"})
        self.assertEqual(apply_confirmed_corrections([repaired], [review]),
                         ([old["id"]], []))
        self.assertFalse(unsupported_copy_artifacts(source, {
            "english_summary": repaired["english_summary"],
            "short_english_summary": repaired["ai_announcement"]["summary"],
        }))

    def test_stale_or_protected_record_is_atomic_hold(self):
        for mutation in (
            {"human_reviewed": True},
            {"source_text_chars": 1},
            {"source_revision_pending": True, "source_revision_sha256": "f" * 64},
            {"ai_announcement_attempt": {"status": "failed"}},
            {"ai_announcement": {**self.item()["ai_announcement"], "summary": "Changed verdict"}},
        ):
            with self.subTest(mutation=mutation):
                original = self.item()
                original.update(mutation)
                held = copy.deepcopy(original)
                self.assertEqual(apply_confirmed_corrections([held], [self.review]),
                                 ([], [original["id"]]))
                self.assertEqual(held, original)

    def test_format_marks_and_observed_chain_guard_without_changing_source(self):
        source = self.ai_review["reviewed_source_text"]
        self.assertTrue(unsupported_copy_artifacts(source, {
            "english_summary": "A valid sentence,\u2064joined\u200dwords.",
            "short_english_summary": "A proposed EU-sectoral-strategy.",
        }))
        literal = "The publisher wrote EU-sectoral-strategy and used \u200d in its original."
        self.assertFalse(unsupported_copy_artifacts(literal, {
            "short_english_summary": literal,
        }))


if __name__ == "__main__":
    unittest.main()
