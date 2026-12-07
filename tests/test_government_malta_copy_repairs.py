"""Exercise the runner-retrieved original and its exact narrow copy repair."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections


class MaltaCopyRepairTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads((ROOT / 'tests/fixtures/government-copy-malta-pr262114.json').read_text())

    def test_exact_native_source_detects_the_join_and_accepts_complete_corrected_prose(self):
        source = self.fixture['source_text']
        correction = self.fixture['correction']
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), self.fixture['source_text_sha256'])
        self.assertIn('The Malta Trust Foundation', source)
        issues = unsupported_copy_artifacts(source, correction['copy_before'])
        self.assertTrue(any(x['artifact'] == 'maltatrustfoundation' for x in issues))
        self.assertEqual(unsupported_copy_artifacts(source, {'english_summary': correction['english_summary']}), [])
        self.assertLessEqual(len(correction['english_summary'].split()), 45)

    def test_private_holds_other_fields_and_signed_decisions_survive_the_exact_copy_repair(self):
        correction = self.fixture['correction']
        item = copy.deepcopy(self.fixture['saved_record'])
        item['ai_announcement_attempt'] = {'status':'failed','source':'retained original failed seed'}
        item['translation_checkpoint'] = {'held':{'error':'retained failure'}}
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [correction]), ([item['id']], []))
        self.assertEqual(item, {**before, 'english_summary': correction['english_summary'],
                                'source_text_sha256':correction['source_text_sha256']})
        self.assertEqual(apply_confirmed_corrections([item], [correction]), ([item['id']], []))
        for change in [{'human_reviewed': True}, {'source_text_sha256':'f'*64},
                       {'english_summary':'A later independently corrected summary.'}]:
            held = {**before, **change}
            original = copy.deepcopy(held)
            self.assertEqual(apply_confirmed_corrections([held], [correction]), ([], [held['id']]))
            self.assertEqual(held, original)


if __name__ == '__main__':
    unittest.main()
