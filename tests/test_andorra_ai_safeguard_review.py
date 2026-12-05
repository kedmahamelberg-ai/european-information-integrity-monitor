import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections
from government_topic_contract import TOPIC_GUIDANCE

class AndorraSafeguardReviewTests(unittest.TestCase):
    def setUp(self):
        self.correction = next(x for x in json.loads((ROOT / 'data/government_corrections.json').read_text()) if x['id'] == '4382e3d7c0f6a2acc89d')
        self.item = dict(country='Andorra', country_code='AD', id=self.correction['id'], url=self.correction['source_url'], title='Andorra defensa davant del Consell d’Europa un model educatiu que dona veu als joves i els fa partícips de les decisions', published_at='2026-12-03T23:00:00+00:00', published_date='2026-12-04', classification_status='needs_review', classification_error='http_400_invalid_prompt')

    def test_exact_hold_is_repaired_and_protected_without_model_or_human_approval(self):
        row = copy.deepcopy(self.item)
        self.assertEqual(apply_confirmed_corrections([row], [self.correction]), ([row['id']], []))
        self.assertEqual(row['topics'], ['artificial_intelligence'])
        self.assertEqual(row['classification_status'], 'provisional')
        self.assertTrue(row['source_reviewed'])
        self.assertFalse(row['human_reviewed'])
        self.assertNotIn('classification_error', row)
        self.assertIn('personal-data protection', row['english_summary'])
        self.assertEqual(row['published_date'], '2026-12-04')
        self.assertEqual(apply_confirmed_corrections([row], [self.correction]), ([row['id']], []))

    def test_changed_source_different_failure_and_signed_review_stay_held(self):
        for extra in [dict(source_text_sha256='different-source'), dict(title='Revised source'), dict(classification_error='different-stage'), dict(human_reviewed=True)]:
            row = {**self.item, **extra}
            original = copy.deepcopy(row)
            self.assertEqual(apply_confirmed_corrections([row], [self.correction]), ([], [row['id']]))
            self.assertEqual(row, original)

    def test_prompt_distinguishes_protective_ai_policy_from_routine_training(self):
        self.assertIn('named plan', TOPIC_GUIDANCE)
        self.assertIn('unrelated privacy boilerplate or teacher training alone', TOPIC_GUIDANCE)
        self.assertIn('ordinary training', TOPIC_GUIDANCE)

if __name__ == '__main__':
    unittest.main()
