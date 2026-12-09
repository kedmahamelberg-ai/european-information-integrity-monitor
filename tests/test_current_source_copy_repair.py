"""Copy reviewed on a current official page must not rewrite the saved source."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections
from government_copy_contract import unsupported_copy_artifacts

REVIEWS = json.loads((ROOT / 'data/government_corrections.d/2026-12-09-current-source-copy.json').read_text())
REVIEWS += json.loads((ROOT / 'data/government_corrections.d/2026-12-09-malta-hospital-copy.json').read_text())


class CurrentSourceCopyRepair(unittest.TestCase):
    def item(self, review):
        return {'id':review['id'], **review['reviewed_identity'],
                **review['copy_before'],
                'source_text_sha256':review['saved_source_text_sha256'],
                'classification_status':'provisional',
                'topics':['economic_financial_security'],
                'ai_announcement':{'status':'excluded'}}

    def test_exact_bounded_repairs_and_holds(self):
        for review in REVIEWS:
            with self.subTest(id=review['id']):
                item = self.item(review)
                before = copy.deepcopy(item)
                field = review['review_scope'][0]
                self.assertTrue(unsupported_copy_artifacts('', {field: before[field]}))
                self.assertFalse(unsupported_copy_artifacts('', {field: review[field]}))
                self.assertEqual(apply_confirmed_corrections([item], [review]), ([item['id']], []))
                self.assertEqual(item[field], review[field])
                self.assertEqual(item['source_text_sha256'], before['source_text_sha256'])
                self.assertEqual(item['topics'], before['topics'])
                self.assertEqual(item['ai_announcement'], before['ai_announcement'])
                self.assertEqual(apply_confirmed_corrections([item], [review]), ([item['id']], []))
                stale = self.item(review)
                stale['source_text_chars'] += 1
                self.assertEqual(apply_confirmed_corrections([stale], [review]), ([], [stale['id']]))
                signed = self.item(review)
                signed['human_reviewed'] = True
                self.assertEqual(apply_confirmed_corrections([signed], [review]), ([], [signed['id']]))
                held = self.item(review)
                held['source_revision_pending'] = True
                self.assertEqual(apply_confirmed_corrections([held], [review]), ([], [held['id']]))

    def test_literal_source_hyphen_chain_is_not_rewritten(self):
        review = next(row for row in REVIEWS if row['id'] == '2281e6579f7372ce7fbe')
        old = review['copy_before']['english_summary']
        self.assertTrue(unsupported_copy_artifacts('', {'english_summary': old}))
        self.assertFalse(unsupported_copy_artifacts(old, {'english_summary': old}))


if __name__ == '__main__':
    unittest.main()
