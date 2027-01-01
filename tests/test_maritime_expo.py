import copy
from collect_government_news import source_contains_quotes
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class MaritimeExpo(unittest.TestCase):
    def test_exact_excerpts_preserve_speakers_and_labels(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_maritime_expo.json').read_text())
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
                if ident == 'cf8fa8a7501c4dcf18b5':
                    from collect_government_news import validate_ai_announcement_output
                    ai = row['ai_announcement']
                    self.assertEqual(validate_ai_announcement_output(pin['reviewed_source_text'],dict(ai,substantive=True)),ai)
                    self.assertIn('Bosch', ai['headline'])
                    self.assertIn('up from last year',row['english_summary'])
                    self.assertEqual(row['ai_announcement_source_reviewed_sha256'],pin['reviewed_source_sha256'])
                    later = dict(original,ai_announcement={'status':'excluded','reason':'incidental_ai_reference'})
                    self.assertEqual(apply_confirmed_corrections([later],[step]),([], [ident]))
                else:
                    self.assertIn('Lazaro reaffirmed',row['english_summary'])
                    self.assertIn('eliminate internal and external interference',row['short_rationale'])
                    self.assertIn('oppose malicious provocations',row['short_rationale'])
                    self.assertIn('oppose malicious provocations',row['english_summary'])
                    self.assertIn('political prejudice and self-interest',row['short_rationale'])
                    self.assertLessEqual(len(row['english_summary'].split()), 45)
                    previous = dict(row,
                        english_summary="Wang Yi urged the Philippines to uphold its one-China policy and exercise caution on maritime issues. Ma. Theresa Lazaro reaffirmed the policy and backed talks on maritime issues. Both ministers agreed to maintain dialogue and oppose interference.",
                        short_rationale="Wang asserted China’s sovereignty and territorial integrity and alleged interference by Philippine politicians. Lazaro proposed dialogue on maritime issues. Both sides agreed to maintain diplomatic contact, oppose interference and manage differences.")
                    self.assertEqual(apply_confirmed_corrections([dict(previous,short_rationale='later')],[step]),([], [ident]))
                    self.assertEqual(apply_confirmed_corrections([previous],[step]),([ident], []))
                    self.assertEqual(previous,row)
                for field in ('topics',):
                    self.assertEqual(row[field], original[field])
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    if ident == 'cf8fa8a7501c4dcf18b5':
                        self.assertIn('exceeded last year', new['summary'])
                        self.assertEqual(new, dict(old, summary=new['summary'], evidence_quote=new['evidence_quote']))
                        continue
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(english_summary='later edit'),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)
