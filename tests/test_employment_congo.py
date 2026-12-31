import copy
from collect_government_news import source_contains_quotes
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class EmploymentCongo(unittest.TestCase):
    def test_exact_excerpts_preserve_speakers_and_labels(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_employment_congo.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            pin = step.get('sector_excerpt_followup', step)
            self.assertFalse(source_contains_quotes(pin['reviewed_source_text'], original))
            row = copy.deepcopy(original)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                self.assertTrue(source_contains_quotes(pin['reviewed_source_text'], row))
                for part in [row, *row['viewpoints'], *row['roles']]:
                    self.assertIn(part['evidence_quote'], pin['reviewed_source_text'])
                if ident == 'c80515d9194fc81242ae':
                    self.assertEqual(row['topics'], ['health_biosecurity'])
                    self.assertIn('combating the Ebola epidemic', row['evidence_quote'])
                    self.assertTrue(row['related'])
                    fields = ['ai_announcement']
                else:
                    self.assertIn('Maimai reported', row['english_summary'])
                    self.assertIn('five-year employment plan', row['ai_announcement']['summary'])
                    self.assertEqual(row['ai_announcement']['status'], 'included')
                    fields = ['topics','short_rationale']
                for field in fields:
                    self.assertEqual(row[field], original[field])
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(english_summary='later edit'),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
