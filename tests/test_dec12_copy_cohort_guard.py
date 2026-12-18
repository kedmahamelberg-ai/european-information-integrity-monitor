"""Pin official-source reviews for five malformed government summaries."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint

FIXTURES = {
    '95e98d03b186a7e2fe85': ('malta-single-market', 'artificial intelligence'),
    'b59bbf6ddff9614c26b2': ('malta-hunting-judgment', 'Kumitat ORNIS'),
    'c13bbb759637d94c4cca': ('croatia-family-vehicles', '308 obitelji'),
    'cbb647b8aed72358f1b2': ('andorra-ces-quotas', '150 autoritzacions'),
    'cd36ebc6f9bdc6322dd5': ('switzerland-libya-sanctions', 'Libyan Investment Authority'),
}

class CopyCohortGuardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads((ROOT / 'data/government_corrections.d' /
            '2026-12-12-copy-cohort-summary.json').read_text())

    def item(self, row):
        item = {**row['reviewed_identity'], 'id': row['id'],
                'country_code': 'MT',
                'source_text_sha256': row['saved_source_text_sha256'],
                'classification_status': 'needs_review' if row['id'] == 'b59bbf6ddff9614c26b2' else 'provisional',
                'english_summary': row['copy_before']['english_summary'],
                'topics': [], 'ai_announcement': {'status': 'excluded', 'reason': 'no_explicit_ai_reference'}}
        if 'ticker_message' in row['copy_before']:
            item['ticker_message'] = row['copy_before']['ticker_message']
        if item['classification_status'] == 'needs_review':
            item['classification_error'] = 'unsupported_generated_copy_artifact'
            native = (ROOT / 'tests/fixtures/dec12-malta-hunting-saved-native.txt').read_text()
            translation = (ROOT / 'tests/fixtures/dec12-malta-hunting-saved-translation.txt').read_text()
            rejected = json.loads((ROOT / 'tests/fixtures/dec12-malta-hunting-rejected-output.json').read_text())
            self.assertEqual(hashlib.sha256(native.encode()).hexdigest(), row['saved_native_sha256'])
            self.assertEqual(hashlib.sha256(translation.encode()).hexdigest(), row['saved_translation_sha256'])
            self.assertEqual(hashlib.sha256(json.dumps(rejected, ensure_ascii=False,
                sort_keys=True, separators=(',', ':')).encode()).hexdigest(),
                row['rejected_response_sha256'])
            item['text'] = native
            item['english_translation'] = translation
            item['classification_diagnostics'] = {
                'stage': row['rejected_stage'],
                'request_sha256': row['rejected_request_sha256'],
                'rejected_output': rejected,
            }
        self.assertEqual(source_evidence_fingerprint(item), row['source_evidence_fingerprint'])
        return item

    def test_exact_source_and_guard(self):
        self.assertEqual(set(FIXTURES), {r['id'] for r in self.rows})
        for row in self.rows:
            with self.subTest(id=row['id']):
                slug, marker = FIXTURES[row['id']]
                source = (ROOT / 'tests/fixtures' / f'dec12-{slug}-source.txt').read_text()
                self.assertEqual(hashlib.sha256(source.encode()).hexdigest(),
                                 row['reviewed_current_source_sha256'])
                self.assertEqual(len(source), row['reviewed_current_source_text_chars'])
                self.assertIn(marker, source)
                self.assertTrue(unsupported_copy_artifacts(source,
                    {'english_summary': row['copy_before']['english_summary']}))
                self.assertFalse(unsupported_copy_artifacts(source,
                    {'english_summary': row['english_summary']}))
                self.assertLessEqual(len(row['english_summary'].split()), 45)

    def test_bounded_correction_public_and_private(self):
        for row in self.rows:
            for public in (False, True):
                with self.subTest(id=row['id'], public=public):
                    item = self.item(row)
                    before = copy.deepcopy(item)
                    self.assertEqual(apply_confirmed_corrections([item], [row], public=public),
                                     ([item['id']], []))
                    self.assertEqual(item['english_summary'], row['english_summary'])
                    for field in ('topics', 'ai_announcement', 'classification_status', 'classification_error'):
                        self.assertEqual(item.get(field), before.get(field))
                    stale = self.item(row)
                    stale['english_summary'] = 'A later reviewed summary.'
                    self.assertEqual(apply_confirmed_corrections([stale], [row], public=public),
                                     ([], [stale['id']]))

    def test_needs_review_exception_is_narrow(self):
        row = next(r for r in self.rows if r['id'] == 'b59bbf6ddff9614c26b2')
        item = self.item(row)
        item['classification_error'] = 'provider_policy_denial'
        self.assertEqual(apply_confirmed_corrections([item], [row], public=True),
                         ([], [item['id']]))
