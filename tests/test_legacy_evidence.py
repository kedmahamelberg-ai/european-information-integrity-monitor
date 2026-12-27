import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections


class LegacyEvidence(unittest.TestCase):
    def test_exact_quote_only(self):
        folder = ROOT / 'data/government_corrections.d'
        pins = [pin for path in sorted(folder.glob('*-legacy-evidence*.json'))
                for pin in json.loads(path.read_text())]
        self.assertGreaterEqual(len(pins), 37)
        self.assertEqual(len(pins), len({pin['id'] for pin in pins}))
        for pin in pins:
            self.assertNotIn(pin['quote_before'], pin['reviewed_source_text'])
            row = dict(pin['reviewed_identity'], id=pin['id'], classification_status='provisional',
                       evidence_quote=pin['quote_before'], topics=['unchanged'])
            expected = row.copy()
            if 'prior_viewpoint' in pin:
                row['viewpoints'] = [pin['prior_viewpoint']]
                expected['viewpoints'] = [dict(pin['prior_viewpoint'], evidence_quote=pin['viewpoint_quote'])]
                for invalid in ([], [dict(pin['prior_viewpoint'], speaker='changed')]):
                    stale = dict(row, viewpoints=invalid)
                    self.assertEqual(apply_confirmed_corrections([stale], [pin]), ([], [row['id']]))
                    self.assertEqual(stale, dict(row, viewpoints=invalid))
            for changes, edits in [({'human_reviewed': True}, {}), ({'source_revision_pending':True}, {}),
                                    ({'evidence_quote':'different'}, {}), ({'title':'other'}, {}),
                                    ({'source_text_sha256': '0' * 64}, {}),
                                    ({}, {'evidence_quote':'a fabricated replacement'}),
                                    ({}, {'reviewed_source_text':'truncated'})]:
                item = dict(row, **changes)
                before = item.copy()
                self.assertEqual(apply_confirmed_corrections([item], [dict(pin, **edits)])[0], [])
                self.assertEqual(item, before)
            item = row.copy()
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item], [pin]), ([row['id']], []))
                self.assertNotIn(' Media advisory ', item['evidence_quote'])
                self.assertIn(item['evidence_quote'], pin['reviewed_source_text'])
                self.assertEqual(item, dict(expected, evidence_quote=pin['evidence_quote'],
                                            source_text_sha256=pin['source_text_sha256']))

    def test_summary_then_literal_quote_is_atomic(self):
        from government_reviews import load_confirmed_corrections
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        review = next(r for r in reviews if r['id'] == '9a49ee3d80907fa308de')
        pin = review['literal_quote_followup']
        row = dict(pin['reviewed_identity'], id=pin['id'], classification_status='provisional',
                   english_summary='previous wording', evidence_quote=pin['quote_before'])
        for changes in ({'human_reviewed': True}, {'evidence_quote':'different'},
                        {'source_text_sha256':'0'*64}):
            item = dict(row, **changes)
            self.assertEqual(apply_confirmed_corrections([item], reviews), ([], [row['id']]))
            self.assertEqual(item, dict(row, **changes))
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([row], reviews), ([row['id']], []))
            self.assertEqual(row['english_summary'], review['english_summary'])
            self.assertEqual(row['evidence_quote'], pin['evidence_quote'])

    def test_inline_markup_spacing(self):
        from audit_government_sources import literal_audit_match
        self.assertTrue(literal_audit_match('enforcing the Fisheries Act . Anyone', 'enforcing the Fisheries Act.'))
        self.assertFalse(literal_audit_match('enforcing the Fisheries Act . Anyone', 'enforcing the Act.'))
        self.assertFalse(literal_audit_match('cost 5 .25 million', 'cost 5.25 million'))
        self.assertFalse(literal_audit_match('Fisheries Act . Anyone', 'Fisheries Act, Anyone'))

    def test_viewpoint_review_survives_quote_correction(self):
        from government_reviews import load_confirmed_corrections
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        review = next(r for r in reviews if r['id'] == '8ce93afe952ea3ad203f')
        pin = review['literal_quote_followup']
        row = dict(pin['reviewed_identity'], id=pin['id'], classification_status='provisional',
                   viewpoints=[], evidence_quote=pin['quote_before'])
        for changes in ({'human_reviewed': True}, {'evidence_quote': 'new evidence'},
                        {'source_text_sha256': '0'*64}):
            item = dict(row, **changes)
            self.assertEqual(apply_confirmed_corrections([item], reviews), ([], [row['id']]))
            self.assertEqual(item, dict(row, **changes))
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([row], reviews), ([row['id']], []))
            self.assertEqual(row['viewpoints'], review['viewpoints'])
            self.assertEqual(row['evidence_quote'], pin['evidence_quote'])
