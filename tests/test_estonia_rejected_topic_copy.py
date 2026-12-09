"""A source-reviewed copy repair must leave a failed topic decision held."""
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

MANIFEST = json.loads((ROOT / 'data/government_corrections.d/2026-12-09-estonia-rejected-copy.json').read_text())[0]


class RejectedTopicCopy(unittest.TestCase):
    def fixture(self):
        review = copy.deepcopy(MANIFEST)
        native = 'Official source describes a planned Baltic security meeting. ' * 8
        translation = 'The prime ministers plan security talks in Tallinn. ' * 8
        rejected = {'topics':['military_defence'], 'ticker_message':'Fused andeastern-bordercountries.'}
        request_sha = 'a' * 64
        review['reviewed_native_sha256'] = hashlib.sha256(native.encode()).hexdigest()
        review['reviewed_translation_sha256'] = hashlib.sha256(translation.encode()).hexdigest()
        review['rejected_request_sha256'] = request_sha
        review['rejected_response_sha256'] = hashlib.sha256(json.dumps(
            rejected, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        item = {'id':review['id'], **review['reviewed_identity'],
                'english_summary':review['copy_before']['english_summary'],
                'text':native, 'english_translation':translation,
                'classification_status':'needs_review',
                'classification_error':'unsupported_generated_copy_artifact',
                'classification_diagnostics':{'stage':'topic_review',
                    'source_sha256':review['reviewed_translation_sha256'],
                    'request_sha256':request_sha, 'rejected_output':rejected},
                'ai_announcement':{'status':'excluded'},
                'topics':None}
        review['source_evidence_fingerprint'] = source_evidence_fingerprint(item)
        return item, review

    def test_exact_copy_only_and_idempotent(self):
        item, review = self.fixture()
        old = copy.deepcopy(item)
        self.assertTrue(unsupported_copy_artifacts('', {'english_summary':old['english_summary']}))
        self.assertFalse(unsupported_copy_artifacts('', {'english_summary':review['english_summary'],
            'ticker_message':review['ticker_message']}))
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([item['id']], []))
        self.assertEqual(item['english_summary'], review['english_summary'])
        self.assertEqual(item['ticker_message'], review['ticker_message'])
        for field in ('text','english_translation','classification_status','classification_error',
                      'classification_diagnostics','ai_announcement','topics'):
            self.assertEqual(item[field], old[field])
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([item['id']], []))

    def test_rejects_changed_input_and_signed_review(self):
        item, review = self.fixture()
        item['text'] += 'Changed.'
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))
        item, review = self.fixture()
        item['human_reviewed'] = True
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))
        item, review = self.fixture()
        item['classification_diagnostics']['policy_denial'] = True
        self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))


if __name__ == '__main__':
    unittest.main()
