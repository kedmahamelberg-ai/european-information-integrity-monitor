"""Keep parliamentary approval distinct from completed EU ratification."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import copy_fact_issues
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint
from government_topic_contract import topic_rationale_conflicts


class SanMarinoAssociationStageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / 'data/government_corrections.d/2026-12-09-san-marino-association-stage.json'
        cls.correction = json.loads(path.read_text())[0]
        cls.source = cls.correction['reviewed_source_text']

    def test_source_stage_copy_guard(self):
        self.assertTrue(copy_fact_issues(self.source, {
            'ticker_message': 'San Marino’s parliament ratifies its EU Association Agreement.'}))
        self.assertEqual(copy_fact_issues(self.source, {
            'ticker_message': self.correction['ticker_message']}), [])
        self.assertIn(self.correction['evidence_quote'], self.source)
        self.assertIn(self.correction['viewpoints'][0]['evidence_quote'], self.source)

    def test_economic_topic_rationale_contradiction_is_held(self):
        old = ('No specific security threat or resilience measure is identified; '
               'economic-financial security is evidenced by general opportunities.')
        self.assertTrue(topic_rationale_conflicts(
            'The article does not identify a specific security threat or resilience measure. '
            + old, ['diplomacy_alliances', 'economic_financial_security']))
        self.assertFalse(topic_rationale_conflicts(
            self.correction['short_rationale'], self.correction['topics']))

    def test_source_bound_correction_preserves_identity_and_ai(self):
        c = self.correction
        before = {
            'id': c['id'], 'url': c['source_url'],
            'title': c['reviewed_identity']['title'],
            'published_at': c['reviewed_identity']['published_at'],
            'published_date': '2026-11-25',
            'source_text_chars': c['reviewed_identity']['source_text_chars'],
            'translated_text_chars': c['reviewed_identity']['translated_text_chars'],
            'classification_status': 'provisional', 'relevance': 'related',
            'topics': ['diplomacy_alliances', 'economic_financial_security'],
            'ai_announcement': {'status': 'excluded', 'reason': 'no_ai_in_saved_monitor_record'},
            'english_summary': 'San Marino’s council approved ratification.',
            'ticker_message': 'San Marino’s parliament ratifies its EU Association Agreement.',
        }
        self.assertEqual(source_evidence_fingerprint(before), c['source_evidence_fingerprint'])
        item = copy.deepcopy(before)
        self.assertEqual(apply_confirmed_corrections([item], [c]), ([c['id']], []))
        self.assertEqual(item['topics'], ['diplomacy_alliances'])
        self.assertEqual(item['published_date'], before['published_date'])
        self.assertEqual(item['ai_announcement'], before['ai_announcement'])
        self.assertFalse(item['human_reviewed'])
        self.assertEqual(item['source_text_sha256'], c['reviewed_source_sha256'])
        after = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [c]), ([c['id']], []))
        self.assertEqual(item, after)


if __name__ == '__main__':
    unittest.main()
