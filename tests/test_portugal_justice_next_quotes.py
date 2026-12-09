"""The Portuguese communiqué keeps its classification and literal native quotes."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections


class PortugalJusticeNextQuotesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = json.loads((ROOT / 'data/government_corrections.d/'
            '2026-12-09-portugal-justice-next-quotes.json').read_text())[0]
        cls.original = json.loads((ROOT / 'tests/fixtures/'
            'portugal-justice-next-quotes.json').read_text())

    def test_native_quotes_replace_only_reconstructed_english_quotes(self):
        self.assertFalse(source_contains_quotes(self.review['reviewed_source_text'],
                                               self.review['metadata_before']))
        self.assertTrue(source_contains_quotes(self.review['reviewed_source_text'],
                                              self.review['metadata_after']))
        item = copy.deepcopy(self.original)
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                             ([item['id']], []))
        expected = copy.deepcopy(self.original)
        expected.update(self.review['metadata_after'])
        expected['source_text_sha256'] = self.review['reviewed_source_sha256']
        self.assertEqual(item, expected)
        self.assertEqual(item['topics'], [])
        self.assertEqual(item['ai_announcement'], self.original['ai_announcement'])

    def test_changed_source_or_signed_review_blocks_repair(self):
        for change in ('source', 'signed', 'invented_quote'):
            item = copy.deepcopy(self.original)
            review = copy.deepcopy(self.review)
            if change == 'source': item['source_text_sha256'] = '0' * 64
            elif change == 'signed': item['human_reviewed'] = True
            else: review['metadata_after']['evidence_quote'] = 'A statement absent from the source.'
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [review]),
                             ([], [item['id']]))
            self.assertEqual(item, before)


if __name__ == '__main__':
    unittest.main()
