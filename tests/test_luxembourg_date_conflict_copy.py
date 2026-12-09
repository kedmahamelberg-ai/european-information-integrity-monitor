"""A publisher date conflict can receive bounded copy without approving labels."""
import copy
import hashlib
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint
from government_copy_contract import unsupported_copy_artifacts

MANIFEST = json.loads((ROOT / 'data/government_corrections.d/2026-12-09-luxembourg-date-conflict-copy.json').read_text())[0]


class PublisherDateConflictCopy(unittest.TestCase):
    def fixture(self):
        review = copy.deepcopy(MANIFEST)
        translation = ('On 7 December 2025, the minister attended the EPSCO meeting. '
                       'The Commission presented its proposal on 15 September 2026. ') * 6
        review['reviewed_translation_sha256'] = hashlib.sha256(translation.encode()).hexdigest()
        item = {'id': review['id'], **review['reviewed_identity'],
                'published_date': '2026-12-07', 'text': None,
                'english_translation': translation,
                'english_summary': review['copy_before']['english_summary'],
                'classification_status': 'needs_review',
                'classification_error': 'unsupported_generated_copy_artifact',
                'ai_announcement': {'status': 'excluded'}, 'topics': None}
        review['source_evidence_fingerprint'] = source_evidence_fingerprint(item)
        return item, review

    def test_exact_copy_only_and_idempotent(self):
        item, review = self.fixture()
        before = copy.deepcopy(item)
        self.assertTrue(unsupported_copy_artifacts('', {'english_summary': before['english_summary']}))
        self.assertFalse(unsupported_copy_artifacts('', {'english_summary': review['english_summary']}))
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([item['id']], []))
        self.assertEqual(item['english_summary'], review['english_summary'])
        for field in ('text', 'english_translation', 'classification_status',
                      'classification_error', 'ai_announcement', 'topics', 'published_date'):
            self.assertEqual(item[field], before[field])
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([item['id']], []))

    def test_changed_evidence_and_policy_hold_rejected(self):
        item, review = self.fixture()
        item['english_translation'] += 'Changed.'
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))
        item, review = self.fixture()
        item['human_reviewed'] = True
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))
        item, review = self.fixture()
        item['classification_diagnostics'] = {'policy_denial': True}
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))
        item, review = self.fixture()
        review['publisher_body_date'] = '7 décembre 2026'
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))


if __name__ == '__main__':
    unittest.main()
