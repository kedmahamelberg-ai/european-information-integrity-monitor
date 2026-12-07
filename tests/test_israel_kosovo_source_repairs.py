"""Legacy country codes and nonliteral quotes cannot re-enter new model output."""
import copy
import json
from pathlib import Path
import unittest
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import collect_government_news as collector

class IsraelKosovoSourceRepairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wanted={'1987e6a5464a14872e7d','3a09d781fdd176eb0da9'}
        cls.repairs={x['id']:x for x in json.loads((ROOT/'data/government_corrections.json').read_text()) if x['id'] in wanted}
    def test_exact_country_guard_rejects_both_actual_legacy_identifiers(self):
        for entity,legacy,correct in [('Israel','OTHER','ISR'),('Kosovo','XK','XKX')]:
            record={'roles':[{'entity':entity,'entity_code':legacy}]}
            self.assertFalse(collector.role_country_codes_match(record),entity)
            record['roles'][0]['entity_code']=correct
            self.assertTrue(collector.role_country_codes_match(record),entity)
    def test_every_repaired_evidence_quote_is_continuous_in_complete_publisher_english(self):
        self.assertEqual(len(self.repairs),2)
        for record in self.repairs.values():
            source=record['translation_evidence']['english_translation']
            self.assertTrue(collector.source_contains_quotes(source,record))
            self.assertTrue(collector.role_country_codes_match(record))
            broken=copy.deepcopy(record)
            broken['roles'][0]['evidence_quote']='KRE is one hundred percent owned by the Republic of Kosovo. ... we reduce the need for imports during peak hours'
            self.assertFalse(collector.source_contains_quotes(source,broken))
    def test_board_preparation_is_preserved_instead_of_claiming_batteries_are_operating(self):
        record=self.repairs['3a09d781fdd176eb0da9']
        self.assertIn('prepare the enterprise for operation',record['roles'][0]['evidence_quote'])
        self.assertIn('preparations for battery operations continue',record['english_summary'])
        self.assertNotIn('economic_financial_security',record['topics'])
        self.assertNotIn('migration_displacement',self.repairs['1987e6a5464a14872e7d']['topics'])
