import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import ai_context_only


class EducationContext(unittest.TestCase):
    def test_generic_tail_is_context_but_a_rollout_is_specific(self):
        review = json.loads((ROOT / 'data/government_corrections.d/2026-12-25-china-degree-programs.json').read_text())[0]
        quote = review['ai_announcement_before']['evidence_quote']
        self.assertTrue(review['reviewed_source_text'].endswith(quote))
        self.assertTrue(ai_context_only(quote))
        self.assertFalse(ai_context_only(quote.rstrip('.') + ', launching AI tutors in 30 schools.'))
        self.assertFalse(ai_context_only('China introduced AI training for 500 teachers.'))
