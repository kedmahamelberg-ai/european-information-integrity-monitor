import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class XiamenPopulation(unittest.TestCase):
    def test_exact_input_and_preserved_ai(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_xiamen_population.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)

            pin = step.get('nested_quote_followup', step)
            public = copy.deepcopy(original)
            private = copy.deepcopy(original)
            if pin.get('reviewed_quote_failure'):
                private['english_translation'] = pin['reviewed_source_text']
                stale = dict(private, english_translation='different')
                self.assertEqual(apply_confirmed_corrections([stale], [step]), ([], [ident]))
            for row, mode in ((private, False), (public, True)):
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [step], public=mode), ([ident], []))
                    self.assertEqual(row['classification_status'], 'provisional')
                    self.assertFalse(row['human_reviewed'])
                    self.assertNotIn('classification_error', row)
                    self.assertEqual(row['topics'], [])
                    self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                    for part in [row, *row['viewpoints']]:
                        self.assertIn(part['evidence_quote'], pin['reviewed_source_text'])
            for change in (dict(human_reviewed=True), dict(evidence_quote='Changed'),
                           dict(source_revision_pending=True), dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step], public=True), ([], [ident]))
                self.assertEqual(before, held)
