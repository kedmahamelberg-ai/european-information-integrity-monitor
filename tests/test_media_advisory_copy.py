import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from government_copy_contract import copy_fact_issues
from government_reviews import apply_confirmed_corrections


class MediaAdvisoryCopyTests(unittest.TestCase):
    def test_bare_future_announcement_does_not_disclose_a_measure(self):
        source = ('Natural Resources Canada Media advisory. Minister Hodgson '
                  'will make a significant announcement regarding the future '
                  'of Canada’s forest sector. Media availability will follow. '
                  'Briefing materials remain embargoed until his remarks.')
        old = 'Minister Hodgson will announce a forest-sector measure at a November 27 press conference.'
        new = 'Minister Hodgson will make a forest-sector announcement at a November 27 press conference.'
        self.assertEqual(len(copy_fact_issues(source, {'ticker_message':old})), 1)
        self.assertEqual(copy_fact_issues(source, {'ticker_message':new}), [])
        detailed = source + ' The minister will announce a funding measure for mills.'
        self.assertEqual(copy_fact_issues(detailed, {'ticker_message':old}), [])

    def test_exact_source_review_changes_only_the_ticker(self):
        row = json.loads((ROOT / 'tests/fixtures/dec8-forest-advisory-copy.json').read_text())
        correction = next(c for c in json.loads((ROOT / 'data/government_corrections.json').read_text())
                          if c['id'] == row['id'])
        original = json.loads(json.dumps(row))
        self.assertEqual(apply_confirmed_corrections([row], [correction]), ([row['id']], []))
        self.assertEqual(row['ticker_message'],
                         'Natural Resources Minister Tim Hodgson will make a forest-sector announcement at a November 27 press conference.')
        for key in original:
            if key != 'ticker_message':
                self.assertEqual(row[key], original[key])
        self.assertEqual(apply_confirmed_corrections([row], [correction]), ([row['id']], []))
        for change in ({'human_reviewed': True}, {'source_text_sha256': 'f' * 64},
                       {'published_at': '2027-01-01T00:00:00Z'}):
            altered = {**original, **change}
            self.assertEqual(apply_confirmed_corrections([altered], [correction]),
                             ([], [row['id']]))


if __name__ == '__main__':
    unittest.main()
