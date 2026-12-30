import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class SecurityScope(unittest.TestCase):
    def test_exact_sources_without_changing_civilian_eligibility(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_finance_wetlands.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            body = step.get('literal_excerpt_followup', step)['reviewed_source_text']
            row = copy.deepcopy(original)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                for part in [row, *row['viewpoints'], *row['roles']]:
                    self.assertIn(part['evidence_quote'], body)
                self.assertEqual(row['english_summary'], original['english_summary'])
                if ident == '902c930a4fb1772c6dd8':
                    self.assertFalse(row['related'])
                    self.assertEqual(row['topics'], [])
                    self.assertEqual(row['ai_announcement']['status'], 'included')
                    self.assertIn(row['ai_announcement']['evidence_quote'], body)
                    self.assertEqual(row['viewpoints'][0]['evidence_quote'],row['ai_announcement']['evidence_quote'])
                elif ident == '8dcef13be6d8767c597d':
                    self.assertEqual(row['topics'], ['water','climate_environment'])
                    self.assertEqual(row['ai_announcement'],original['ai_announcement'])
                else:
                    self.assertEqual(row['ai_announcement'],original['ai_announcement'])
            for change in (dict(human_reviewed=True),dict(evidence_quote='Later decision'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
