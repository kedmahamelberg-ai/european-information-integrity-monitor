import copy
from collect_government_news import source_contains_quotes
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class SpaceServices(unittest.TestCase):
    def test_exact_excerpts_preserve_speakers_and_labels(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_space_services.json').read_text())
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
                for field in ('topics', 'ai_announcement', 'short_rationale', 'english_summary'):
                    self.assertEqual(row[field], original[field])
                if ident == 'ca15236e2ba8e00eb87f':
                    self.assertIn('Zardari praises', row['ticker_message'])
                    self.assertEqual(apply_confirmed_corrections([dict(original, ticker_message='later')], [step]), ([],[ident]))
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    if old['speaker'] == 'Yang Zhengwei':
                        self.assertIn('certainty', new['summary'])
                        self.assertNotIn('growth', new['summary'])
                        self.assertEqual(new, dict(old, summary=new['summary'], evidence_quote=new['evidence_quote']))
                        changed = copy.deepcopy(original)
                        changed['viewpoints'][1]['summary'] = 'later'
                        self.assertEqual(apply_confirmed_corrections([changed], [step]), ([],[ident]))
                        continue
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
