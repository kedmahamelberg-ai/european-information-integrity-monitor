import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections


class CabinetReview(unittest.TestCase):
    def test_summary_is_scoped(self):
        pin, = json.loads((ROOT / 'data/government_corrections.d/2026-12-30-italy-cabinet.json').read_text())
        key = pin['id']
        row = dict(pin['reviewed_identity'], **pin['reviewed_fields_before'], id=key,
                   topics=['military_defence', 'cyber', 'civil_protection'],
                   source_text_sha256=pin['source_text_sha256'], relevance='related',
                   classification_status='provisional')
        for change in (dict(human_reviewed=True), dict(english_summary='Changed'), dict(source_text_sha256='different')):
            self.assertEqual(apply_confirmed_corrections([dict(row, **change)], [pin]), ([], [key]))
        for public in (False, True):
            item = copy.deepcopy(row)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item], [pin], public=public), ([key], []))
                self.assertEqual(item['topics'], row['topics'])
                self.assertLessEqual(len(item['english_summary'].split()), 45)
                for phrase in ('parliamentary guidance', 'cyber', 'provisionally', 'Martino', 'Sirico'):
                    self.assertIn(phrase, item['english_summary'])
