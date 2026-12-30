import copy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class ApecOutreach(unittest.TestCase):
    def test_civilian_ai_preserved_and_excerpts_literal(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_apec_outreach.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            pin = step.get('literal_excerpt_followup', step)
            row = copy.deepcopy(original)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                for part in [row, *row['viewpoints'], *row['roles']]:
                    self.assertIn(part['evidence_quote'], pin['reviewed_source_text'])
                if 'prior_apec_copy' in pin:
                    self.assertFalse(row['related'])
                    self.assertEqual(row['topics'], [])
                    self.assertEqual(row['ai_announcement']['status'], 'included')
                    self.assertIn(row['ai_announcement']['evidence_quote'], pin['reviewed_source_text'])
                    self.assertEqual(row['ticker_message'], original['ticker_message'])
                    self.assertEqual(row['primary_narrative'], 'none_unclear')
                else:
                    self.assertEqual(row['topics'], original['topics'])
                    self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                for field in ('english_summary',):
                    self.assertEqual(row[field], original[field])
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
