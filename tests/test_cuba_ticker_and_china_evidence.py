import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_copy_contract import unsupported_copy_artifacts, ticker_tail_issues
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class GovernmentCopy(unittest.TestCase):
    def test_ticker_and_literal_viewpoints(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-cuba-and-china.json').read_text())
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        self.assertEqual(len(pins), 3)
        for pin in pins:
            row = dict(copy.deepcopy(pin.get('quote_context', pin.get('copy_before'))),
                       **pin['reviewed_identity'], id=pin['id'], classification_status='provisional')
            if pin.get('copy_only'):
                source = 'We reaffirm the importance of full respect for Cuba’s sovereignty.'
                row['source_text_sha256'] = pin['source_text_sha256']
                before = pin['copy_before']
                self.assertTrue(unsupported_copy_artifacts(source, before))
                self.assertFalse(list(ticker_tail_issues(source, {
                    'ticker_message': before['ticker_message'].replace('Cubanian?', 'sovereignty?')})))
                self.assertFalse(list(ticker_tail_issues(source, {
                    'ticker_message': before['ticker_message'].replace('Canada,', 'Will')})))
            else:
                source = pin['reviewed_source_text']
                self.assertFalse(source_contains_quotes(source, row))
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], reviews), ([pin['id']], []))
                if pin.get('copy_only'):
                    self.assertEqual(row['ticker_message'], pin['ticker_message'])
                    self.assertFalse(unsupported_copy_artifacts(source, {'ticker_message': row['ticker_message']}))
                else:
                    self.assertTrue(source_contains_quotes(source, row))
