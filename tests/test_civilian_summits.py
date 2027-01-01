import copy
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class CivilianSummits(unittest.TestCase):
    def test_distinguish_civilian_cooperation_from_security(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_civilian_summits.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            pin = step.get('literal_excerpt_followup', step)
            row = copy.deepcopy(original)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                for part in [row, *row['viewpoints'], *row['roles']]:
                    self.assertIn(part['evidence_quote'], pin['reviewed_source_text'])
                self.assertFalse(row['related'])
                self.assertEqual(row['topics'], [])
                if ident in ("a4db83995e5414b97cb7", "a5b20dbff694aaba6c32"):
                    self.assertEqual(row["ai_announcement"]["reason"], "passing_sector_or_agenda_list")
                else:
                    self.assertEqual(row["ai_announcement"]["status"], "included")
                    self.assertIn(row["ai_announcement"]["evidence_quote"], pin["reviewed_source_text"])
                if original['ai_announcement']['status'] == 'included':
                    self.assertEqual(original['ai_announcement'], row['ai_announcement'])
                if ident == 'a5b20dbff694aaba6c32':
                    self.assertIn('29 outcomes', row['english_summary'])
                    self.assertNotIn('agree', row['ticker_message'])
                    drift = dict(original, english_summary='Changed')
                    self.assertEqual(apply_confirmed_corrections([drift], [step]), ([],[ident]))
                else:
                    for field in ('english_summary', 'ticker_message'):
                        self.assertEqual(row[field], original[field])
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(topics=[]),dict(ai_announcement={}),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)

    def test_cica_only_exact_allegation(self):
        import audit_government_sources as audit
        item, issue = json.loads(Path(__file__).with_name('fixture_cica_scope.json').read_text())
        self.assertIn('civil_protection', item['topics'])
        self.assertTrue(audit.source_reviewed_nonfinding(item, issue))
        self.assertFalse(audit.source_reviewed_nonfinding(dict(item, topics=[]), issue))
        self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, explanation='Changed')))
