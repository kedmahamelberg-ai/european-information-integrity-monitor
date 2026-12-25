import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import government_reviews as reviews


class LegacyFeedTests(unittest.TestCase):
    def test_requires_independent_source_and_decision_match(self):
        pins = json.loads((ROOT / "data/government_legacy_ai_exclusions.json").read_text())
        for ident, pin in pins.items():
            correction = dict(review_decision="remove_artificial_intelligence_topic_after_full_source_review",
                              short_rationale=pin["short_rationale"])
            row = dict(id=ident, url=pin["url"], human_reviewed=True,
                       classification_status="human_reviewed", short_rationale=pin["short_rationale"],
                       ai_announcement_review_version=1, ai_announcement=pin["before"])
            with patch.object(reviews, "source_evidence_fingerprint",
                              return_value=pin["source_evidence_fingerprint"]):
                verdict = reviews.legacy_feed_exclusion(row, correction, {})
                self.assertEqual(verdict["status"], "excluded")
                for change in (dict(id="other"), dict(source_revision_pending=True),
                               dict(ai_announcement=verdict), dict(short_rationale="new review")):
                    self.assertIsNone(reviews.legacy_feed_exclusion(dict(row, **change), correction, {}))
                self.assertIsNone(reviews.legacy_feed_exclusion(row, correction, {"status": "completed"}))
                self.assertIsNone(reviews.legacy_feed_exclusion(row, dict(correction, ai_announcement={}), {}))
            self.assertIsNone(reviews.legacy_feed_exclusion(row, correction, {}))
