import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class NestedCommerceQuotes(unittest.TestCase):
    def test_literal_and_stale(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-commerce-quotes.json').read_text())
        pins.extend(json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-literal-viewpoints.json').read_text()))
        pins.extend(json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-study-sport.json').read_text()))
        self.assertEqual(len(pins), 8)
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        for p in pins:
            original = dict(copy.deepcopy(p['quote_context']), **p['reviewed_identity'],
                            id=p['id'], classification_status='provisional',
                            source_reviewed=bool(p.get('legacy_viewpoint_quote')))
            self.assertFalse(source_contains_quotes(p['reviewed_source_text'], original))
            for public in (True, False):
                row = copy.deepcopy(original)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], reviews, public=public),
                                     ([p['id']], []))
                    self.assertEqual(row['evidence_quote'], original['evidence_quote'])
                    self.assertTrue(source_contains_quotes(p['reviewed_source_text'], row))
                for change in (dict(human_reviewed=True), dict(evidence_quote='Changed'),
                               dict(source_revision_pending=True), dict(viewpoints=[])):
                    row = dict(original, **change)
                    before = copy.deepcopy(row)
                    self.assertEqual(apply_confirmed_corrections([row], reviews, public=public),
                                     ([], [p['id']]))
                    self.assertEqual(row, before)
