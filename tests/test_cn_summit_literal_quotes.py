"""The China-ASEAN summit record must cite continuous official passages."""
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


class ChinaSummitLiteralQuotesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        path = ROOT / 'data/government_corrections.d/2026-12-09-china-asean-summit-literal-quotes.json'
        cls.review = json.loads(path.read_text())[0]

    def test_scoped_evidence_is_literal_and_source_bound(self):
        review = self.review
        source = review['reviewed_source_text']
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), review['reviewed_source_sha256'])
        self.assertEqual(len(source), review['reviewed_identity']['source_text_chars'])
        self.assertFalse(source_contains_quotes(source, review['metadata_before']))
        self.assertTrue(source_contains_quotes(source, review['metadata_after']))
        self.assertEqual(set(review['review_scope']), {'evidence_quote', 'roles'})

    def test_literal_repair_composes_with_later_source_review(self):
        review = self.review
        original = json.loads((ROOT / 'tests/fixtures/china-asean-security-taxonomy.json').read_text())
        self.assertEqual(source_evidence_fingerprint(original), review['source_evidence_fingerprint'])
        item = copy.deepcopy(original)
        literal_only = {key:value for key,value in review.items()
                        if key != 'source_taxonomy_followup'}
        self.assertEqual(apply_confirmed_corrections([item], [literal_only]), ([review['id']], []))
        self.assertEqual(item['topics'], original['topics'])
        self.assertEqual(item['ai_announcement'], original['ai_announcement'])
        self.assertEqual(item['evidence_quote'], review['metadata_after']['evidence_quote'])
        self.assertEqual(item['roles'], review['metadata_after']['roles'])
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([review['id']], []))
        for field in ('published_date', 'url', 'title'):
            self.assertEqual(item[field], original[field])
        self.assertNotIn('artificial_intelligence', item['topics'])
        self.assertEqual(item['ai_announcement']['status'], 'included')
        self.assertFalse(item.get('human_reviewed', False))
        self.assertEqual(item['evidence_quote'], review['metadata_after']['evidence_quote'])
        self.assertEqual(item['roles'], review['metadata_after']['roles'])
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([review['id']], []))


if __name__ == '__main__':
    unittest.main()
