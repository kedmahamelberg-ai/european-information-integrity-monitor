"""Keep the APEC source's reviewed copy and literal evidence together."""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class ChinaApecLiteralQuotesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = json.loads((ROOT / 'data/government_corrections.json').read_text())
        cls.review = next(row for row in rows if row.get('id') == '988bc52e00995f14128a')

    def original(self):
        c = self.review
        return {
            'id': c['id'], 'url': c['source_url'],
            'title': 'China is advocate, promoter, forerunner in Asia-Pacific economic cooperation: Xi',
            'published_at': '2026-11-18T16:00:00+00:00', 'published_date': '2026-11-19',
            'source_text_chars': 1320, 'translated_text_chars': 1312,
            'source_text_sha256': c['source_text_sha256'],
            'classification_status': 'provisional', 'relevance': 'related',
            'topics': ['diplomacy_alliances', 'economic_financial_security',
                       'technology_supply_chains', 'energy', 'food_security',
                       'artificial_intelligence', 'climate_environment'],
            'ai_announcement': {'status': 'legacy_security_ai', 'reason': 'existing_ai_topic'},
            'english_summary': c['english_summary'], 'ticker_message': c['ticker_message'],
            'evidence_quote': ('He stressed the importance of development, calling on regional economies '
                               'to advance cooperation on energy and food security, cross-border '
                               'anti-corruption governance, and the green and low-carbon transition.'),
            'viewpoints': [{'speaker': 'Chinese President Xi Jinping',
                            'summary': ('Xi advocated stronger Asia-Pacific economic cooperation, including '
                                        'trade and investment facilitation, digital infrastructure and AI adoption, '
                                        'and cooperation on energy, food security and low-carbon development.'),
                            'target': 'APEC economies and Asia-Pacific cooperation',
                            'speaker_sentiment': 'positive',
                            'evidence_quote': ('Xi said efforts should be made to facilitate trade and investment, '
                                               'advance digitalization, and lower barriers to both.')}],
            'viewpoint_structure': 'single_viewpoint',
        }

    def test_exact_publisher_body_and_only_two_quote_repairs(self):
        c = self.review
        original = self.original()
        source = c['reviewed_source_text']
        self.assertEqual(len(source), original['source_text_chars'])
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), c['reviewed_source_sha256'])
        self.assertEqual(source_evidence_fingerprint(original), c['source_evidence_fingerprint'])
        self.assertFalse(source_contains_quotes(source, original))
        repaired = copy.deepcopy(original)
        self.assertEqual(apply_confirmed_corrections([repaired], [c]), ([c['id']], []))
        self.assertTrue(source_contains_quotes(source, repaired))
        for field in ('topics', 'ai_announcement', 'english_summary', 'ticker_message',
                      'published_date', 'url', 'title'):
            self.assertEqual(repaired[field], original[field])
        self.assertFalse(repaired['human_reviewed'])
        self.assertEqual(repaired['evidence_quote'], c['evidence_quote'])
        self.assertEqual(repaired['viewpoints'], c['viewpoints'])

    def test_guard_rejects_reconstructed_quote_and_changed_source(self):
        c = self.review
        for key, value in [('evidence_quote', 'A reconstructed quotation.'),
                           ('reviewed_source_text', c['reviewed_source_text'] + ' Changed.')]:
            with self.subTest(key=key):
                bad = copy.deepcopy(c)
                bad[key] = value
                self.assertEqual(apply_confirmed_corrections([self.original()], [bad]),
                                 ([], [c['id']]))


if __name__ == '__main__':
    unittest.main()
