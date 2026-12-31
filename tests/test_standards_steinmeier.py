import copy
from collect_government_news import source_contains_quotes
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class StandardsSteinmeier(unittest.TestCase):
    def test_exact_excerpts_preserve_speakers_and_labels(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_standards_steinmeier.json').read_text())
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
                if 'speaker_copy_before' in step:
                    self.assertIn('Steinmeier backed dialogue', row['english_summary'])
                    self.assertNotIn('Both emphasized', row['english_summary'])
                    changed = dict(original, english_summary='Later reviewed copy')
                    self.assertEqual(apply_confirmed_corrections([changed], [step]), ([],[ident]))
                else:
                    self.assertEqual(row['english_summary'], original['english_summary'])
                if ident == 'c15fecb228fe25892d82':
                    self.assertEqual(row['ai_announcement'], dict(status='excluded',reason='passing_sector_or_agenda_list'))
                    self.assertEqual(row['ai_announcement_source_reviewed_sha256'], pin['reviewed_source_sha256'])
                    later = dict(original, ai_announcement={'status':'included'})
                    self.assertEqual(apply_confirmed_corrections([later], [step]), ([],[ident]))
                else:
                    self.assertEqual(row['ai_announcement'],original['ai_announcement'])
                for field in ('topics','short_rationale'):
                    self.assertEqual(row[field], original[field])
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
