import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import fused_copy_artifacts
from government_reviews import apply_confirmed_corrections


class JoinedYearRepair(unittest.TestCase):
    def test_only_exact_summaries_change(self):
        path = ROOT / 'data/government_corrections.d/2026-12-17-joined-years.json'
        for row in json.loads(path.read_text()):
            with self.subTest(key=row['id']):
                original = dict(row['reviewed_identity'], id=row['id'],
                                source_text_sha256=row['saved_source_text_sha256'],
                                classification_status='provisional', **row['copy_before'])
                self.assertTrue(fused_copy_artifacts('', row['copy_before']))
                updated = copy.deepcopy(original)
                self.assertEqual(apply_confirmed_corrections([updated], [row]), ([row['id']], []))
                self.assertEqual(updated, dict(original, english_summary=row['english_summary']))
                self.assertFalse(fused_copy_artifacts('', {'english_summary': updated['english_summary']}))
                for change in ({'human_reviewed': True}, {'english_summary': 'Newer copy.'},
                               {'source_revision_pending': True}, {'source_text_sha256': 'x' * 64}):
                    other = dict(original, **change)
                    self.assertEqual(apply_confirmed_corrections([other], [row]), ([], [row['id']]))
                    self.assertEqual(other, dict(original, **change))
