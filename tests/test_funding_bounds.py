import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import copy_fact_issues


class FundingBoundsTests(unittest.TestCase):
    def test_round_and_project(self):
        rows = json.loads((ROOT / "data/government_corrections.d/2026-12-21-canada-winter-copy.json").read_text())
        row = next(r for r in rows if r['id'] == 'b49564095f734c09ea16')
        source = 'More than $142 million in total. The first intake of more than $142 million includes $17.7 million.'
        self.assertTrue(copy_fact_issues(source, row['copy_before']))
        self.assertIn('more than $142 million', row['english_summary'])
        self.assertFalse(copy_fact_issues(source, row))
        self.assertFalse(copy_fact_issues(source, {'english_summary': 'A $17.7 million project.'}))

    def test_preserve_caps_but_defer_ambiguous_values(self):
        for bound in ('up to', 'at least', 'over'):
            source = f'Grants of {bound} $5 million.'
            exact = {'short_english_summary': 'The $5 million grant.'}
            self.assertTrue(copy_fact_issues(source, exact))
            self.assertFalse(copy_fact_issues(source, {'english_summary': 'The $5 million threshold.'}))
            self.assertFalse(copy_fact_issues(source + ' A separate $5 million grant.', exact))
            self.assertFalse(copy_fact_issues(source, {'english_summary': source}))

    def test_private_investment_goal_keeps_its_own_bound(self):
        source = 'Create at least 200 jobs and mobilize over $200 million in private investment.'
        wrong = {'short_english_summary': 'It targets at least 200 jobs and $200 million in private investment.'}
        self.assertTrue(copy_fact_issues(source, wrong))
        self.assertFalse(copy_fact_issues(source, {'english_summary': 'It targets at least 200 jobs and over $200 million in private investment.'}))
        self.assertFalse(copy_fact_issues(source, {'english_summary': 'Between $100 million and $200 million in private investment.'}))
