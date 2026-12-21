import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import copy_fact_issues, unsupported_copy_artifacts


class CanadianTopicTickerTests(unittest.TestCase):
    def test_source_scope_survives_shortening(self):
        rows = json.loads((ROOT / 'data/government_corrections.d/2026-12-21-canada-topic-tickers.json').read_text())
        required = {
            'a93c5902566d2f0a5dee': 'subject to ratification by four First Nations',
            '08197945109565c1edd0': 'AI trial',
            'bfd5ffba63bf157e9103': 'Philippe Archambault',
            '34091a696a5f98bfdb7d': 'progress in police talks',
        }
        self.assertEqual(len(rows), len(required))
        for row in rows:
            with self.subTest(item=row['id']):
                self.assertTrue(row['rejected_topic_copy_only'])
                self.assertIn(required[row['id']], row['ticker_message'])
                self.assertLessEqual(len(row['ticker_message'].split()), 18)
                self.assertLessEqual(len(row['english_summary'].split()), 45)
                fields = {k: row[k] for k in row['review_scope']}
                self.assertFalse(unsupported_copy_artifacts('', fields))
                self.assertFalse(copy_fact_issues('', fields))
                if row['id'] == '08197945109565c1edd0':
                    self.assertIn('nearly $5 million for four', row['english_summary'])
                    self.assertIn('over $2 million to demonstrate', row['english_summary'])
