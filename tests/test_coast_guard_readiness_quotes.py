"""Canadian Coast Guard readiness evidence must be literal at every level."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class CoastGuardEvidence(unittest.TestCase):
    def test_role_only_paraphrase_and_replay(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-coast-guard-readiness.json').read_text())
        self.assertEqual(len(pins), 2)
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        for pin in pins:
            with self.subTest(id=pin['id']):
                review = next(r for r in reviews if r['id'] == pin['id'])
                source = pin['reviewed_source_text']
                row = dict(copy.deepcopy(pin['quote_context']), **pin['reviewed_identity'],
                           id=pin['id'], country_code='CA', classification_status='provisional',
                           source_reviewed=bool(pin.get('legacy_role_quote')),
                           related=True, relevance='related')
                self.assertFalse(source_contains_quotes(source, row))
                self.assertTrue(source_contains_quotes(source, dict(row, roles=[])))
                protected = dict(copy.deepcopy(row), human_reviewed=True)
                apply_confirmed_corrections([protected], [review])
                self.assertEqual(protected['roles'], row['roles'])
                changed = copy.deepcopy(row)
                changed['roles'][0]['evidence_quote'] = 'updated by another reviewer'
                prior = copy.deepcopy(changed)
                self.assertEqual(apply_confirmed_corrections([changed], [review]), ([], [pin['id']]))
                self.assertEqual(changed, prior)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [review]), ([pin['id']], []))
                    self.assertTrue(source_contains_quotes(source, row))
                    self.assertEqual(row['roles'][0]['role'], 'readiness')
                    self.assertEqual(row['viewpoints'], pin['quote_context']['viewpoints'])
                    self.assertFalse(row.get('human_reviewed'))
