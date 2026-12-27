import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import copy_fact_issues
from government_reviews import apply_confirmed_corrections


class MeetingEvidence(unittest.TestCase):
    def test_scope_and_quotes(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-27-uk-meetings.json').read_text())
        self.assertEqual(len(pins), 2)
        for pin in pins:
            source = pin['reviewed_source_text']
            row = dict(pin['reviewed_identity'], id=pin['id'], classification_status='provisional',
                       evidence_quote=pin['quote_before'], viewpoints=pin.get('prior_viewpoints') or [pin['prior_viewpoint']])
            if 'ticker_before' in pin:
                row['ticker_message'] = pin['ticker_before']
                row['roles'] = [pin['prior_role']]
                for roles in ([], [dict(pin['prior_role'], role='changed')]):
                    stale = dict(row, roles=roles)
                    self.assertEqual(apply_confirmed_corrections([stale], pins), ([], [row['id']]))
                    self.assertEqual(stale, dict(row, roles=roles))
                self.assertTrue(copy_fact_issues(source, row))
                self.assertFalse(copy_fact_issues(source + ' ' + row['ticker_message'], row))
                stale = dict(row, ticker_message='Changed')
                self.assertEqual(apply_confirmed_corrections([stale], pins), ([], [row['id']]))
                self.assertEqual(stale, dict(row, ticker_message='Changed'))
            for change in ({'human_reviewed': True}, {'viewpoints': []}, {'source_text_sha256': 'x'}):
                stale = dict(row, **change)
                self.assertFalse(apply_confirmed_corrections([stale], pins)[0])
                self.assertEqual(stale, dict(row, **change))
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], pins), ([row['id']], []))
                self.assertIn(row['evidence_quote'], source)
                for v in row['viewpoints']:
                    self.assertIn(v['evidence_quote'], source)
                if 'ticker_before' in pin:
                    self.assertEqual(row['roles'], [dict(pin['prior_role'], evidence_quote=row['evidence_quote'])])
                    self.assertEqual(row['ticker_message'], pin['ticker_message'])
                    self.assertFalse(copy_fact_issues(source, row))
