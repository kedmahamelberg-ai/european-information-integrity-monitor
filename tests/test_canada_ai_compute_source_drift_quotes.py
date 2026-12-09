"""A changed official page can repair literal quotes without relabelling history."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections


class CanadaAIComputeSourceDriftTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = next(row for row in json.loads((ROOT / 'data/government_corrections.json').read_text())
                          if row.get('id') == '7a75e8b457aad440fea1')
        cls.followup = cls.review['source_drift_quote_followup']
        cls.original = json.loads((ROOT / 'tests/fixtures/'
            'canada-ai-compute-quotes.json').read_text())

    def test_only_three_quotes_change_and_repeat_is_stable(self):
        self.assertNotEqual(self.followup['reviewed_source_sha256'],
                            self.original['source_text_sha256'])
        self.assertFalse(source_contains_quotes(self.followup['reviewed_source_text'],
                                                self.followup['metadata_before']))
        self.assertTrue(source_contains_quotes(self.followup['reviewed_source_text'],
                                               self.followup['metadata_after']))
        item = copy.deepcopy(self.original)
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                             ([item['id']], []))
        expected = copy.deepcopy(self.original)
        expected.update(self.followup['metadata_after'])
        self.assertEqual(item, expected)
        self.assertEqual(item['topics'], self.original['topics'])
        self.assertEqual(item['ai_announcement'], self.original['ai_announcement'])

    def test_changed_checkpoint_or_source_or_signed_review_blocks_repair(self):
        for change in ('checkpoint', 'source', 'signed', 'invented_quote', 'changed_role'):
            item = copy.deepcopy(self.original)
            review = copy.deepcopy(self.review)
            if change == 'checkpoint': item['source_text_sha256'] = '0' * 64
            elif change == 'source': review['source_drift_quote_followup']['reviewed_source_text'] += ' changed'
            elif change == 'signed': item['human_reviewed'] = True
            elif change == 'invented_quote':
                review['source_drift_quote_followup']['metadata_after']['evidence_quote'] = 'Absent from the official page.'
            else:
                review['source_drift_quote_followup']['metadata_after']['roles'][0]['rationale'] = 'Unreviewed new claim.'
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [review]),
                             ([], [item['id']]))
            self.assertEqual(item, before)


if __name__ == '__main__':
    unittest.main()
