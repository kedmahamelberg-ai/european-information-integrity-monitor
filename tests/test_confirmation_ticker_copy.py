import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


class ConfirmationTickerTests(unittest.TestCase):
    def fixture(self):
        row = json.loads((ROOT / 'data/government_corrections.d/2026-12-21-canada-confirmation-tickers.json').read_text())[0]
        source = 'Canada announced funding for infrastructure in Quebec. ' * 10
        request = {'input': [{'role': 'user', 'content': json.dumps({
            'full_official_source': source, 'proposed_evidence': {'climate_environment': source}})}]}
        rejected = {'confirmed_topics': ['climate_environment'], 'ticker_message': 'Funding for,projects.'}
        row['reviewed_native_sha256'] = row['reviewed_translation_sha256'] = hashlib.sha256(source.encode()).hexdigest()
        row['rejected_response_sha256'] = digest(rejected)
        row['rejected_request_sha256'] = digest(request)
        item = {'id': row['id'], **row['reviewed_identity'], **row['copy_before'],
                'source_language': 'en', 'text': source, 'english_translation': source, 'classification_status': 'needs_review',
                'classification_error': 'unsupported_generated_copy_artifact',
                'classification_diagnostics': {'stage': 'topic_confirmation', 'source_text': source,
                    'source_sha256': row['reviewed_native_sha256'], 'request': request,
                    'request_sha256': digest(request), 'rejected_output': rejected}}
        row['source_evidence_fingerprint'] = source_evidence_fingerprint(item)
        return item, row

    def test_only_ticker_changes(self):
        item, row = self.fixture()
        expected = copy.deepcopy(item)
        expected['ticker_message'] = row['ticker_message']
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item], [row]), ([item['id']], []))
            self.assertEqual(item, expected)

    def test_stale_or_protected_evidence(self):
        for reason in ('stage', 'request', 'source', 'human', 'summary', 'existing', 'response'):
            item, row = self.fixture()
            d = item['classification_diagnostics']
            if reason == 'stage':
                d['stage'] = 'topic_review'
            elif reason == 'request':
                d['request']['model'] = 'different'
            elif reason == 'source':
                d['request']['input'][0]['content'] = '{"full_official_source":"different","proposed_evidence":{}}'
                row['rejected_request_sha256'] = d['request_sha256'] = digest(d['request'])
            elif reason == 'human':
                item['human_reviewed'] = True
            elif reason == 'summary':
                row['english_summary'] = 'Changed summary.'
            elif reason == 'existing':
                item['ticker_message'] = 'Existing copy.'
            else:
                d['rejected_output']['ticker_message'] = 'A different response.'
            original = copy.deepcopy(item)
            with self.subTest(reason=reason):
                self.assertEqual(apply_confirmed_corrections([item], [row]), ([], [item['id']]))
                self.assertEqual(item, original)

    def test_summary_repair_requires_matching_defective_checkpoint(self):
        for reason in ('exact', 'missing', 'changed', 'valid', 'bad_fix'):
            item, row = self.fixture()
            del row['rejected_confirmation_ticker_only']
            row['reviewed_confirmation_copy'] = True
            key = hashlib.sha256(('publisher-english-summary-v1\n' + item['text']).encode()).hexdigest()
            old = 'The inquiry aims to prevent similar.'
            if reason == 'valid':
                old = 'They aim to prevent similar incidents.'
            row['copy_before']['english_summary'] = item['english_summary'] = old
            row['english_summary'] = 'The inquiry aims to prevent similar incidents.'
            if reason == 'bad_fix':
                row['english_summary'] = old
            if reason != 'missing':
                item['translation_checkpoint'] = {key: {'short_english_summary': 'Edited.' if reason == 'changed' else old}}
            expected = copy.deepcopy(item)
            if reason == 'exact':
                expected.update(english_summary=row['english_summary'], ticker_message=row['ticker_message'])
            with self.subTest(reason=reason):
                for _ in range(2):
                    applied, stale = apply_confirmed_corrections([item], [row])
                    self.assertEqual(bool(applied), reason == 'exact')
                    self.assertEqual(bool(stale), reason != 'exact')
                    self.assertEqual(item, expected)
