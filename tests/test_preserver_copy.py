import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import unsupported_copy_artifacts


class PreserverCopyTests(unittest.TestCase):
    def test_venue_and_incomplete_ticker(self):
        row = json.loads((ROOT / 'data/government_corrections.d/2026-12-20-preserver.json').read_text())[0]
        source = 'Vancouver, British Columbia – Naming at Seaspan’s Vancouver Shipyards in North Vancouver.'
        rejected = 'Canada named future HMCS Preserver, part of a naval renewal restoring replenishment capability and supporting maritime operations with'
        self.assertIn({'field': 'ticker_message', 'artifact': 'with'},
                      unsupported_copy_artifacts(source, {'ticker_message': rejected}))
        self.assertTrue(row['rejected_topic_copy_only'])
        for field in ('english_summary', 'ticker_message'):
            self.assertIn('in North Vancouver ahead of its launch', row[field])
            self.assertFalse(unsupported_copy_artifacts(source, {field: row[field]}))
