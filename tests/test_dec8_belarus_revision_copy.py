"""Keep the recovered Belarus speech's copy repair source-bound."""

import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections, source_evidence_fingerprint


class BelarusRevisionCopyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads((ROOT / 'tests/fixtures/dec8-belarus-revision-copy.json').read_text())
        cls.review = next(row for row in load_confirmed_corrections(ROOT / 'data/government_corrections.json')
                          if row.get('id') == cls.fixture['id'])

    def test_complete_source_is_pinned_and_copy_guard_rejects_observed_corruption(self):
        case = self.fixture
        self.assertEqual(case['source_chars'], 5159)
        self.assertIn('глобального водного сотрудничества', case['original_tail'])
        self.assertIn('strengthen global water cooperation', case['translation_tail'])
        self.assertTrue(unsupported_copy_artifacts(case['translation_tail'],
                                                    {'english_summary': case['before']}))
        self.assertFalse(unsupported_copy_artifacts(case['translation_tail'],
                                                     {'english_summary': case['after']}))
        self.assertLessEqual(len(case['after'].split()), 45)

    def test_copy_only_review_preserves_labels_and_private_history(self):
        case = self.fixture
        item = {**case['identity'], 'id': case['id'], 'country_code': 'BY',
                'english_summary': case['before'], 'source_text_sha256': case['source_sha256'],
                'classification_status': 'provisional', 'topics': ['water'],
                'ai_announcement': {'status': 'excluded'},
                'translation_checkpoint': {'source_revision_current': case['source_sha256']}}
        self.assertEqual(source_evidence_fingerprint(item), case['source_evidence_fingerprint'])
        before = copy.deepcopy(item)
        applied, held = apply_confirmed_corrections([item], [self.review])
        self.assertEqual((applied, held), ([case['id']], []))
        self.assertEqual(item['english_summary'], case['after'])
        for field in ('topics', 'ai_announcement', 'translation_checkpoint'):
            self.assertEqual(item[field], before[field])
        signed = {**before, 'human_reviewed': True}
        applied, held = apply_confirmed_corrections([signed], [self.review])
        self.assertEqual((applied, held), ([], [case['id']]))
        self.assertEqual(signed['english_summary'], case['before'])

    def test_additional_reviews_load_without_overwriting_existing_ids(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'government_corrections.json'
            path.write_text(json.dumps([{'id': 'existing'}]))
            additions = path.parent / 'government_corrections.d'
            additions.mkdir()
            extra = additions / 'belarus.json'
            extra.write_text(json.dumps([self.review]))
            self.assertEqual([x['id'] for x in load_confirmed_corrections(path)],
                             ['existing', self.fixture['id']])
            extra.write_text(json.dumps([{'id': 'existing'}]))
            with self.assertRaises(ValueError):
                load_confirmed_corrections(path)


if __name__ == '__main__':
    unittest.main()
