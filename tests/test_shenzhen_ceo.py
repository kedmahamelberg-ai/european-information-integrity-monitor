import copy
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections

DATA = Path(__file__).resolve().parents[1] / 'data'


class SummitList(unittest.TestCase):
    def test_security_and_civilian_actions_are_distinct(self):
        ident = '8a3a580f187cb644fc35'
        corrections = load_confirmed_corrections(DATA / 'government_corrections.json')
        source = json.loads((Path(__file__).parent / 'fixture_shenzhen_ceo.json').read_text())[ident]
        row = copy.deepcopy(source)
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([row], corrections), ([ident], []))
            self.assertEqual(row['topics'], ['diplomacy_alliances','technology_supply_chains'])
            self.assertEqual(row['secondary_narratives'], row['topics'][1:])
            self.assertEqual(row['ai_announcement'], source['ai_announcement'])
            self.assertEqual(row['ai_announcement']['status'], 'included')
        for change in (dict(human_reviewed=True),dict(source_text_sha256='changed'),
                       dict(short_rationale='Subsequent review'),dict(topics=['energy'])):
            held = dict(source, **change)
            before = copy.deepcopy(held)
            self.assertEqual(apply_confirmed_corrections([held], corrections), ([],[ident]))
            self.assertEqual(before, held)
