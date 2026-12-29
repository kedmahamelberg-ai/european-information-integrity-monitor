"""Nonliteral viewpoints must fail even with a valid AI announcement."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class ChinaViewpointQuotes(unittest.TestCase):
    def test_literal_viewpoint_preserves_civilian_ai(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-commerce-manufacturing.json').read_text())
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        self.assertEqual(len(pins), 2)
        for pin in pins:
            with self.subTest(id=pin['id']):
                source = pin['reviewed_source_text']
                decision = dict(status='included', evidence_quote=pin['quote_context']['evidence_quote'])
                row = dict(copy.deepcopy(pin['quote_context']), **pin['reviewed_identity'],
                           id=pin['id'], country_code='CN', classification_status='provisional',
                           topics=[], ai_announcement=decision.copy())
                self.assertFalse(source_contains_quotes(source, row))
                self.assertTrue(source_contains_quotes(source, dict(row, viewpoints=[])))
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], reviews), ([pin['id']], []))
                    self.assertTrue(source_contains_quotes(source, row))
                    self.assertEqual(row['ai_announcement'], decision)
                    self.assertEqual(row['topics'], [])
                    self.assertFalse(row.get('human_reviewed'))
