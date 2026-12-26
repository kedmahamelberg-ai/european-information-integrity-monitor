import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import copy_fact_issues, pilot_timing_issues


class PilotTimingTests(unittest.TestCase):
    source = ('De voorbereidingen voor die pilots kunnen daarna worden opgestart, '
              'naar verwachting begin 2027.')

    def test_published_error_and_reviewed_replacement(self):
        pin, = json.loads((ROOT / 'data/government_corrections.d/2026-12-26-dutch-pilot-preparations.json').read_text())
        self.assertTrue(copy_fact_issues(self.source, pin['copy_before']))
        self.assertFalse(copy_fact_issues(self.source, {'english_summary': pin['english_summary']}))

    def test_english_translation_and_separate_dates(self):
        source = 'Preparations for those pilots could start in early 2027.'
        bad = {'ticker_message': 'Police pilots will start in early 2027.'}
        self.assertTrue(pilot_timing_issues(source, bad))
        self.assertFalse(pilot_timing_issues(source + ' ' + bad['ticker_message'], bad))
        for value in ('Preparations for police pilots are planned for early 2027.',
                      'The pilots will start in early 2028.', None):
            self.assertFalse(pilot_timing_issues(source, {'english_summary': value}))
