"""A complete UK readout supports literal joint positions, not economic security."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections


class UKMerzSecurityCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = json.loads((ROOT / 'data/government_corrections.d/'
            '2026-12-09-uk-merz-security-copy.json').read_text())[0]
        cls.original = json.loads((ROOT / 'tests/fixtures/'
            'uk-merz-security-copy.json').read_text())

    def test_exact_source_removes_only_disproved_label_and_reconstructed_quotes(self):
        source = self.review['reviewed_source_text']
        self.assertFalse(source_contains_quotes(source, self.original))
        self.assertTrue(source_contains_quotes(source, self.review))
        item = copy.deepcopy(self.original)
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                             ([item['id']], []))
        self.assertEqual(item['topics'], [
            'information_influence', 'diplomacy_alliances',
            'military_defence', 'migration_displacement'])
        self.assertEqual(item['viewpoint_structure'], 'single_viewpoint')
        self.assertEqual(item['ai_announcement'], self.original['ai_announcement'])
        for field in ('id', 'url', 'title', 'published_at', 'published_date',
                      'english_summary', 'source_text_chars', 'translated_text_chars'):
            self.assertEqual(item[field], self.original[field])
        self.assertTrue(item['source_reviewed'])
        self.assertFalse(item['human_reviewed'])

    def test_changed_source_state_or_nonliteral_quote_is_held(self):
        for case in ('source', 'topics', 'signed', 'invented_quote'):
            item = copy.deepcopy(self.original)
            review = copy.deepcopy(self.review)
            if case == 'source': item['source_text_sha256'] = '0' * 64
            elif case == 'topics': item['topics'] = ['economic_financial_security']
            elif case == 'signed': item['human_reviewed'] = True
            else: review['evidence_quote'] = 'An invented UK-Germany commitment.'
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [review]),
                             ([], [item['id']]))
            self.assertEqual(item, before)


if __name__ == '__main__':
    unittest.main()
