import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class CooperationCrossing(unittest.TestCase):
    def test_official_excerpts_and_security_scope(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_cooperation_crossing.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            from collect_government_news import source_contains_quotes, literal_publisher_english
            pin = step
            source = pin['reviewed_source_text']
            self.assertEqual(literal_publisher_english(original, source), source)
            self.assertFalse(source_contains_quotes(source, original))
            row = copy.deepcopy(original)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                for part in [row, *row['viewpoints'], *row['roles']]:
                    self.assertIn(part['evidence_quote'], pin['reviewed_source_text'])
                self.assertTrue(source_contains_quotes(source, row))
                if 'crossing_scope_before' in step:
                    self.assertFalse(row['related'])
                    self.assertEqual(row['topics'], [])
                    self.assertEqual(row['primary_narrative'], 'none_unclear')
                    changed = dict(original, topics=['other_security'])
                    self.assertEqual(apply_confirmed_corrections([changed], [step]), ([],[ident]))
                else:
                    self.assertEqual(row['topics'], original['topics'])
                    self.assertEqual(row['short_rationale'], original['short_rationale'])
                for field in ('ai_announcement', 'english_summary'):
                    self.assertEqual(row[field], original[field])
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
