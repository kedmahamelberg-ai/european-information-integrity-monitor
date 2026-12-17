import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import viewpoint_structure_issues
from government_reviews import apply_confirmed_corrections


class MontenegroExcise(unittest.TestCase):
    def test_exact_empty_position_only(self):
        path = ROOT / 'data/government_corrections.d/2026-12-17-montenegro-excise.json'
        review, = json.loads(path.read_text())
        record = dict(review['reviewed_identity'], id=review['id'], topics=[],
                      classification_status='provisional', viewpoint_structure='single_viewpoint',
                      viewpoints=[], ai_announcement={'status': 'excluded'})
        self.assertTrue(viewpoint_structure_issues(record))
        for change in ({'human_reviewed': True}, {'source_revision_pending': True},
                       {'source_text_sha256': '0' * 64}, {'viewpoints': [{'speaker': 'Other'}]}):
            held = dict(record, **change)
            self.assertEqual(apply_confirmed_corrections([held], [review]), ([], [record['id']]))
            self.assertEqual(held, dict(record, **change))
        for public in (False, True):
            updated = copy.deepcopy(record)
            for _ in range(2):
                applied, stale = apply_confirmed_corrections([updated], [review], public=public)
                self.assertEqual((applied, stale), ([record['id']], []))
                self.assertFalse(viewpoint_structure_issues(updated))
                self.assertEqual(updated, dict(record, viewpoints=review['viewpoints'],
                                              source_text_sha256=review['reviewed_source_sha256']))
