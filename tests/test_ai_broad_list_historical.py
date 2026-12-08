import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from government_reviews import apply_confirmed_corrections
from government_copy_contract import ai_quote_names_funded_project


class HistoricalListOnlyAiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = json.loads((ROOT / 'tests/fixtures/dec8-ai-list-only-provisional.json').read_text())
        all_corrections = json.loads((ROOT / 'data/government_corrections.json').read_text())
        cls.corrections = {row['id']: row for row in all_corrections
                           if row['id'] in {item['id'] for item in cls.rows}}

    def test_nine_full_source_reviews_change_only_ai_verdict(self):
        self.assertEqual(len(self.rows), 9)
        for original in self.rows:
            with self.subTest(id=original['id']):
                row = copy.deepcopy(original)
                correction = self.corrections[row['id']]
                self.assertEqual(apply_confirmed_corrections([row], [correction]),
                                 ([row['id']], []))
                self.assertEqual(row['ai_announcement'],
                                 {'status': 'excluded', 'reason': 'passing_sector_or_agenda_list'})
                for key in original:
                    if key != 'ai_announcement':
                        self.assertEqual(row[key], original[key])
                prior = copy.deepcopy(row)
                self.assertEqual(apply_confirmed_corrections([row], [correction]),
                                 ([row['id']], []))
                self.assertEqual(row, prior)
                public = copy.deepcopy(original)
                self.assertEqual(apply_confirmed_corrections([public], [correction], public=True),
                                 ([row['id']], []))
                self.assertEqual(public['ai_announcement'], row['ai_announcement'])

    def test_stale_identity_status_and_signed_review_hold_all_steps(self):
        for original in self.rows:
            correction = self.corrections[original['id']]
            changes = [{'source_text_sha256': 'f' * 64},
                       {'human_reviewed': True},
                       {'published_at': '2027-01-01T00:00:00Z'},
                       {'source_revision_pending': True}]
            if 'ai_broad_list_followup' not in correction:
                changes.append({'classification_status': 'needs_review'})
            # A prior source-reviewed correction may legitimately take a held
            # historical seed to provisional before this AI-only follow-up.
            for change in changes:
                with self.subTest(id=original['id'], change=change):
                    row = {**copy.deepcopy(original), **change}
                    prior = copy.deepcopy(row)
                    self.assertEqual(apply_confirmed_corrections([row], [correction]),
                                     ([], [row['id']]))
                    self.assertEqual(row, prior)

    def test_concrete_funded_ai_item_remains_eligible(self):
        full = ('Novid Inc. is receiving: $965,000 (non-repayable) to invest '
                'in new equipment, software, AI, robotics and business systems.')
        self.assertTrue(ai_quote_names_funded_project(full))
        self.assertFalse(ai_quote_names_funded_project(
            'The investments support defence, artificial intelligence, life sciences and housing.'))


if __name__ == '__main__':
    unittest.main()
