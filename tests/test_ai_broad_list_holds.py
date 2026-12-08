import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from collect_government_news import ModelOutputError, validate_ai_announcement_output
from government_copy_contract import ai_quote_only_middle_of_list, ai_quote_names_funded_project
from government_reviews import apply_confirmed_corrections


class AiBroadListHoldsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = json.loads((ROOT / 'tests/fixtures/dec8-ai-list-only-held.json').read_text())
        corrections = json.loads((ROOT / 'data/government_corrections.json').read_text())
        cls.rows = rows
        cls.corrections = {row['id']: row for row in corrections
                           if row['id'] in {item['id'] for item in rows}}

    def test_exact_list_only_verdicts_are_excluded_without_lifting_classification_hold(self):
        for original in self.rows:
            with self.subTest(id=original['id']):
                row = copy.deepcopy(original)
                correction = self.corrections[row['id']]
                self.assertTrue(ai_quote_only_middle_of_list(
                    correction['ai_announcement_before']['evidence_quote']))
                self.assertEqual(apply_confirmed_corrections([row], [correction]),
                                 ([row['id']], []))
                self.assertEqual(row['ai_announcement'],
                                 {'status': 'excluded', 'reason': 'passing_sector_or_agenda_list'})
                for key in original:
                    if key != 'ai_announcement':
                        self.assertEqual(row[key], original[key])
                before = copy.deepcopy(row)
                self.assertEqual(apply_confirmed_corrections([row], [correction]),
                                 ([row['id']], []))
                self.assertEqual(row, before)
                public = copy.deepcopy(original)
                self.assertEqual(apply_confirmed_corrections([public], [correction], public=True),
                                 ([row['id']], []))
                self.assertEqual(public['ai_announcement'], row['ai_announcement'])

    def test_other_status_source_and_signed_review_cannot_be_overwritten(self):
        for original in self.rows:
            correction = self.corrections[original['id']]
            for change in ({'classification_status': 'provisional'},
                           {'source_text_sha256': 'f' * 64},
                           {'human_reviewed': True},
                           {'published_at': '2027-01-01T00:00:00Z'},
                           {'source_revision_pending': True}):
                with self.subTest(id=original['id'], change=change):
                    row = {**copy.deepcopy(original), **change}
                    before = copy.deepcopy(row)
                    self.assertEqual(apply_confirmed_corrections([row], [correction]),
                                     ([], [row['id']]))
                    self.assertEqual(row, before)

    def test_new_list_only_ai_output_is_held_but_project_evidence_passes(self):
        source = ('The ministers discussed logistics, artificial intelligence, '
                  'green industries and youth exchanges.')
        answer = {'substantive': True,
                  'evidence_quote': 'logistics, artificial intelligence, green industries',
                  'headline': 'Ministers discuss AI cooperation',
                  'summary': 'The ministers discussed AI among several fields.'}
        with self.assertRaises(ModelOutputError) as caught:
            validate_ai_announcement_output(source, answer)
        self.assertIn('ai_announcement_evidence_only_broad_list', str(caught.exception))
        project = ('Canada will provide $500,000 to commercialize DistillerSR’s '
                   'AI-enabled literature review platform.')
        self.assertFalse(ai_quote_only_middle_of_list(project))

    def test_named_funded_ai_investment_is_not_held_as_an_incidental_list(self):
        source = ('Novid Inc. is receiving: $965,000 (non-repayable) to invest in '
                  'new equipment, software, AI, robotics and business systems at '
                  'its Rosenort operations.')
        self.assertTrue(ai_quote_only_middle_of_list(source))
        self.assertTrue(ai_quote_names_funded_project(source))
        answer = {'substantive': True, 'evidence_quote': source,
                  'headline': 'Canada funds Novid AI investment',
                  'summary': 'Novid Inc. is receiving $965,000 to invest in AI and other systems.'}
        self.assertEqual(validate_ai_announcement_output(source, answer)['status'],
                         'included')
        broad = ('The investments will help companies scale in areas including '
                 'defence, artificial intelligence, life sciences and construction.')
        self.assertTrue(ai_quote_only_middle_of_list(broad))
        self.assertFalse(ai_quote_names_funded_project(broad))


if __name__ == '__main__':
    unittest.main()
