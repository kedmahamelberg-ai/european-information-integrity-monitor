import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class EmergencyAPEC(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_emergency_apec.json').read_text()).items():
            step = next(c for c in cs if c['id'] == ident)
            body = step['reviewed_source_text']
            self.assertFalse(source_contains_quotes(body, original))
            for public in (False, True):
                row = copy.deepcopy(original)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [step], public=public), ([ident], []))
                    self.assertTrue(source_contains_quotes(body, row))
                    self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                    for part in [row, *row['roles'], *row['viewpoints']]:
                        self.assertIn(part['evidence_quote'], body)
                if ident == 'd03173faab0fb75bf631':
                    self.assertEqual(row['topics'], ['food_security'])
                    self.assertIn('formulated guiding principles', row['evidence_quote'])
                    self.assertTrue(row['related'])
                    self.assertEqual(apply_confirmed_corrections([dict(original, topics=['other'])], [step]), ([], [ident]))
                else:
                    self.assertEqual(row['topics'], ['civil_protection'])
                for change in (dict(human_reviewed=True), dict(source_text_sha256='different'),
                               dict(evidence_quote='reviewed later')):
                    altered = dict(original, **change)
                    before = copy.deepcopy(altered)
                    self.assertFalse(apply_confirmed_corrections([altered], [step])[0])
                    self.assertEqual(altered, before)
