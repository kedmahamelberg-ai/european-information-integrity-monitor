"""Keep the source's actual political victims and literal human-rights quote."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as collector


class NicaraguaOppositionSourceRepair(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = next(row for row in json.loads((ROOT / 'data/government_corrections.json').read_text())
                          if row['id'] == 'fd8ae9a256ee58753059')

    def test_existing_quote_guard_rejects_the_actual_omission(self):
        source = self.review['translation_evidence']['english_translation']
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(), self.review['source_text_sha256'])
        self.assertTrue(collector.source_contains_quotes(source, self.review))
        broken = copy.deepcopy(self.review)
        broken['viewpoints'][0]['evidence_quote'] = 'Nicaraguans must be free to choose their leaders through free, fair and credible elections and to enjoy their human rights.'
        self.assertFalse(collector.source_contains_quotes(source, broken))

    def test_actual_opposition_is_not_replaced_with_the_government_as_victim(self):
        role = self.review['roles'][0]
        self.assertEqual(role['entity'], 'Political opposition in Nicaragua')
        self.assertEqual(role['entity_code'], 'OTHER')
        self.assertEqual(role['role'], 'under_pressure')
        self.assertIn('exclude political opposition', role['evidence_quote'])
        self.assertTrue(collector.role_country_codes_match(self.review))
        self.assertEqual(self.review['topics'], ['political_institutions', 'diplomacy_alliances'])
        self.assertEqual(self.review['reviewed_ai_announcement']['substantive'], False)
