"""A complete-source review keeps civilian AI eligible without security labels."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections


class ChinaAseanSecurityTaxonomyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = json.loads((ROOT / 'data/government_corrections.d/'
            '2026-12-09-china-asean-summit-literal-quotes.json').read_text())[0]
        cls.item = json.loads((ROOT / 'tests/fixtures/'
            'china-asean-security-taxonomy.json').read_text())

    def test_corrects_unsupported_topics_and_retains_source_bound_brief_ai(self):
        item = copy.deepcopy(self.item)
        item['ai_announcement_attempt'] = {'status': 'completed', 'request_number': 1}
        original_attempt = copy.deepcopy(item['ai_announcement_attempt'])
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                             ([item['id']], []))
        self.assertEqual(item['topics'], [
            'diplomacy_alliances', 'sovereignty_borders', 'food_security',
            'civil_protection', 'terrorism_organised_crime'])
        self.assertEqual(item['ai_announcement']['status'], 'included')
        self.assertIn('Year of AI Cooperation', item['ai_announcement']['evidence_quote'])
        self.assertEqual(item['ai_announcement_attempt'], original_attempt)
        self.assertTrue(item['source_reviewed'])
        self.assertFalse(item.get('human_reviewed', False))

    def test_conflicting_source_or_signed_review_cannot_partially_rewrite_quotes(self):
        for change in ('source', 'topics', 'signed', 'failed_attempt', 'invented_ai_quote'):
            item = copy.deepcopy(self.item)
            review = copy.deepcopy(self.review)
            if change == 'source': item['source_text_sha256'] = '0' * 64
            elif change == 'topics': item['topics'] = ['diplomacy_alliances']
            elif change == 'signed': item['human_reviewed'] = True
            elif change == 'failed_attempt': item['ai_announcement_attempt'] = {'status':'failed'}
            else: review['source_taxonomy_followup']['reviewed_ai_announcement']['evidence_quote'] = 'Invented AI cooperation.'
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [review]),
                             ([], [item['id']]))
            self.assertEqual(item, before)


if __name__ == '__main__':
    unittest.main()
