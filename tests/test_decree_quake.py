import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes, literal_publisher_english
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class DecreeQuake(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_decree_quake.json').read_text()).items():
            step = next(c for c in cs if c['id'] == ident)
            body = step['reviewed_source_text']
            self.assertEqual(literal_publisher_english(original, body), body)
            self.assertFalse(source_contains_quotes(body, original))
            for public in (False, True):
                row = copy.deepcopy(original)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [step], public=public), ([ident], []))
                    self.assertTrue(source_contains_quotes(body, row))
                    self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                    self.assertLessEqual(len(row['ticker_message'].split()), 16)
                    for part in [row, *row['roles'], *row['viewpoints']]:
                        self.assertIn(part['evidence_quote'], body)
                self.assertEqual(row['topics'], original['topics'])
                self.assertEqual(row['roles'], original['roles'])

    def test_january_reviewed_lengths(self):
        path = Path(__file__).parents[1] / 'data/government_reviewed_inputs.json'
        items = json.loads(path.read_text())
        for ident, detail in [('e435890db093da03081b', 'proposes'),
                              ('1eb9a5af4c1a4dc46afc', 'non-US content'),
                              ('b1347dabf9b8e74ea23e', 'April 29, 2027')]:
            row, = [x for x in items if x['id'] == ident]
            self.assertLessEqual(len(row['summary'].split()), 45)
            self.assertIn(detail, row['summary'])
