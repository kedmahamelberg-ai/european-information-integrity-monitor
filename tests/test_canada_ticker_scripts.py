import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import unsupported_copy_artifacts


class CanadianTickerTests(unittest.TestCase):
    def test_unrelated_script_at_end_of_english_ticker(self):
        for name, ending, phrase in [
            ('emerging-scholars', 'energy and,পং', 'AI in class action settlements'),
            ('weather-stories', 'climate-disaster风险.', 'targeted warnings'),
        ]:
            with self.subTest(name=name):
                row = json.loads((ROOT / f'data/government_corrections.d/2026-12-21-{name}.json').read_text())[0]
                self.assertTrue(row['rejected_topic_copy_only'])
                self.assertIn(phrase, row['ticker_message'])
                self.assertTrue(unsupported_copy_artifacts(row['english_summary'], {'ticker_message': ending}))
                self.assertFalse(unsupported_copy_artifacts(row['english_summary'], {'ticker_message': row['ticker_message']}))
                self.assertLessEqual(len(row['ticker_message'].split()), 18)
                self.assertLessEqual(len(row['english_summary'].split()), 45)
