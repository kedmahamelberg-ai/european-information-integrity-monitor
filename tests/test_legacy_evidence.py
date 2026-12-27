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
        self.assertGreaterEqual(len(pins), 27)
        self.assertEqual(len(pins), len({pin['id'] for pin in pins}))
        for pin in pins:
            self.assertNotIn(pin['quote_before'], pin['reviewed_source_text'])
            row = dict(pin['reviewed_identity'], id=pin['id'], classification_status='provisional',
                       evidence_quote=pin['quote_before'], topics=['unchanged'])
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
                self.assertEqual(item, dict(row, evidence_quote=pin['evidence_quote'],
                                            source_text_sha256=pin['source_text_sha256']))
