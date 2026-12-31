import copy
from collect_government_news import source_contains_quotes
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class HousingCommemoration(unittest.TestCase):
    def test_exact_excerpts_preserve_speakers_and_verify_labels(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_housing_commemoration.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            pin = step.get('sector_excerpt_followup', step)
            self.assertEqual(source_contains_quotes(pin['reviewed_source_text'], original), ident == 'bd54c3b39bba4390e386')
            row = copy.deepcopy(original)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                self.assertTrue(source_contains_quotes(pin['reviewed_source_text'], row))
                for part in [row, *row['viewpoints'], *row['roles']]:
                    self.assertIn(part['evidence_quote'], pin['reviewed_source_text'])
                if ident == 'bd54c3b39bba4390e386':
                    self.assertEqual(row['topics'], ['sovereignty_borders'])
                    self.assertEqual(row['secondary_narratives'], [])
                    self.assertIn('territorial claim', row['short_rationale'])
                    changed = dict(original, short_rationale='Later review')
                    self.assertEqual(apply_confirmed_corrections([changed], [step]), ([],[ident]))
                else:
                    self.assertEqual(row['topics'], original['topics'])
                for field in ('ai_announcement','english_summary'):
                    self.assertEqual(row[field], original[field])
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
