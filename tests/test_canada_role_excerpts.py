"""Role evidence checks must reach later entries even when the first is exact."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class RoleExcerpts(unittest.TestCase):
    def test_only_the_targeted_quote_changes(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-sanctions-medicines.json').read_text())
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        for pin, index in zip(pins, [2, 0], strict=True):
            with self.subTest(id=pin['id']):
                source = pin['reviewed_source_text']
                row = dict(copy.deepcopy(pin['quote_context']), **pin['reviewed_identity'],
                           id=pin['id'], country_code='CA', classification_status='provisional',
                           related=True, relevance='related')
                self.assertFalse(source_contains_quotes(source, row))
                self.assertTrue(source_contains_quotes(source, dict(row, roles=row['roles'][:index])))
                expected = copy.deepcopy(row['roles'])
                expected[index]['evidence_quote'] = pin['quote_edits'][f'roles[{index}].evidence_quote']
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], reviews), ([pin['id']], []))
                    self.assertEqual(row['roles'], expected)
                    self.assertTrue(source_contains_quotes(source, row))
                    self.assertFalse(row.get('human_reviewed'))
