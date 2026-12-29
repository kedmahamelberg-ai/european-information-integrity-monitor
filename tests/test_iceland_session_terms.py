import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import iceland_session_terms


class SpecialSession(unittest.TestCase):
    def test_native_scope(self):
        pin = next(x for x in json.loads((ROOT / 'data/government_corrections.d/2026-12-29-sector-and-discussion.json').read_text())
                   if 'session_copy_before' in x)
        source = pin['reviewed_source_text']
        for field, value in pin['session_copy_before'].items():
            fixed = iceland_session_terms(source, value)
            self.assertIn('special session on Iran', fixed)
            self.assertNotIn('emergency session', fixed)
            self.assertEqual(iceland_session_terms(source, fixed), fixed)
            self.assertEqual(iceland_session_terms('brýn umræða', value), value)
            if field == 'short_rationale':
                self.assertIn('urgent debate', fixed)
        other = 'An emergency session on Sudan.'
        self.assertEqual(iceland_session_terms(source, other), other)
