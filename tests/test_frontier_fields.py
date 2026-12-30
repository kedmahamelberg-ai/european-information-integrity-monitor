import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes, validate_ai_announcement_output, ModelOutputError
from government_copy_contract import ai_quote_only_middle_of_list
from government_reviews import load_confirmed_corrections, apply_confirmed_corrections


class FrontierFields(unittest.TestCase):
    def test_followup_preserves_prior_review_and_requires_all_quotes(self):
        pin, = json.loads((ROOT / 'data/government_corrections.d/2026-12-30-frontier-fields.json').read_text())
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        source = pin['reviewed_source_text']
        before = pin['ai_announcement_before']
        with self.assertRaisesRegex(ModelOutputError, 'ai_announcement_evidence_only_broad_list'):
            validate_ai_announcement_output(source, dict(before, substantive=True))
        self.assertFalse(ai_quote_only_middle_of_list(before['evidence_quote'] + ' by launching an AI pilot'))
        quotes = pin['topic_review_quotes']
        base = dict(quotes['quote_context'], **quotes['reviewed_identity'],
                    id=pin['id'], classification_status='provisional', source_reviewed=True,
                    ai_announcement=before, ai_announcement_review_version=1,
                    topics=['diplomacy_alliances', 'energy'], related=True)
        for public in (True, False):
            row = copy.deepcopy(base)
            self.assertFalse(source_contains_quotes(source, row))
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], reviews, public=public), ([pin['id']], []))
                self.assertTrue(source_contains_quotes(source, row))
                self.assertEqual(row['topics'], base['topics'])
                self.assertEqual(row['ai_announcement'], pin['ai_announcement_after'])
            for change in (dict(evidence_quote='Changed'), dict(human_reviewed=True),
                           dict(ai_announcement={'status': 'included'}), dict(source_revision_pending=True)):
                row = dict(base, **change)
                original = copy.deepcopy(row)
                self.assertEqual(apply_confirmed_corrections([row], reviews, public=public), ([], [pin['id']]))
                self.assertEqual(row, original)
