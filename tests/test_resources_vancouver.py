import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections


class ResourcesVancouverEvidence(unittest.TestCase):
    def test_quotation_replay_and_stale_copy(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-30-resources-vancouver.json').read_text())
        self.assertEqual(len(pins), 2)
        for pin in pins:
            self.check_pin(pin)

    def check_pin(self, pin):
        pins = [pin]
        for public in (False, True):
            row = dict(pin['quote_context'], **pin['reviewed_identity'],
                       id=pin['id'], classification_status='provisional')
            self.assertFalse(source_contains_quotes(pin['reviewed_source_text'], row))
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], pins, public=public), ([pin['id']], []))
                self.assertTrue(source_contains_quotes(pin['reviewed_source_text'], row))
            for change in (dict(human_reviewed=True), dict(evidence_quote='Changed')):
                self.assertEqual(apply_confirmed_corrections([dict(row, **change)], pins, public=public), ([], [pin['id']]))
