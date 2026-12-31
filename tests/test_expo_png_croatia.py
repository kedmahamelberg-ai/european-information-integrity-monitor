import copy
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections
from collect_government_news import source_contains_quotes


class ExpoPngCroatia(unittest.TestCase):
    def test_exact_evidence_scope_and_replay(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_expo_png_croatia.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            row = copy.deepcopy(original)
            if original['country_code'] == 'CN':
                self.assertFalse(source_contains_quotes(step['reviewed_source_text'], original))
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                for key in ('title','english_summary','ai_announcement','primary_narrative'):
                    self.assertEqual(row[key], original[key])
                if row['country_code'] == 'CN':
                    self.assertTrue(source_contains_quotes(step['reviewed_source_text'], row))
                    self.assertEqual(row['topics'], ['sovereignty_borders','diplomacy_alliances'] if row['related'] else [])
                else:
                    self.assertEqual(row['topics'], original['topics'])
                    self.assertNotIn('will', row['ticker_message'].split())
                    self.assertIn('expects' if ident.startswith('ae0') else 'is investing', row['ticker_message'])
            for change in (dict(human_reviewed=True),dict(source_text_sha256='changed'),
                           dict(ticker_message='New decision') if row['country_code']=='HR' else dict(evidence_quote='Changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
