import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import ModelOutputError, source_contains_quotes, validate_ai_announcement_output
from government_copy_contract import ai_context_only
from government_reviews import apply_confirmed_corrections

PINS = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-china-cooperation.json').read_text())


class CooperationEvidence(unittest.TestCase):
    def test_list_end_and_short_extract(self):
        pin = PINS[1]
        answer = dict(pin['incidental_cooperation_before'], substantive=True)
        for quote in (answer['evidence_quote'], 'the digital economy and artificial intelligence.'):
            with self.assertRaisesRegex(ModelOutputError, 'ai_announcement_only_context'):
                validate_ai_announcement_output(pin['reviewed_source_text'], dict(answer, evidence_quote=quote))
        self.assertFalse(ai_context_only(answer['evidence_quote'][:-1] + ' by opening a joint AI testing centre.'))
        self.assertFalse(ai_context_only('The agencies opened a centre to assess artificial intelligence.'))

    def test_bound_and_idempotent(self):
        for pin in PINS:
            prior = pin.get('incidental_cooperation_before', {'status': 'excluded'})
            base = dict(copy.deepcopy(pin['quote_context']), **pin['reviewed_identity'],
                        id=pin['id'], classification_status='provisional',
                        ai_announcement=prior, ai_announcement_review_version=1)
            for public in (False, True):
                row = copy.deepcopy(base)
                self.assertFalse(source_contains_quotes(pin['reviewed_source_text'], row))
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], PINS, public=public), ([pin['id']], []))
                    self.assertTrue(source_contains_quotes(pin['reviewed_source_text'], row))
                    self.assertEqual(row['ai_announcement']['status'], 'excluded')
                for change in ([dict(human_reviewed=True), dict(source_revision_pending=True)]
                               + ([dict(ai_announcement={'status': 'included'})] if prior['status']=='included' else [])):
                    stale = dict(base, **change)
                    before = copy.deepcopy(stale)
                    self.assertEqual(apply_confirmed_corrections([stale], PINS, public=public), ([], [pin['id']]))
                    self.assertEqual(stale, before)
