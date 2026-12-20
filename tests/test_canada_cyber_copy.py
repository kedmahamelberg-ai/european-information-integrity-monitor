import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import collapsed_source_phrases
from government_reviews import apply_confirmed_corrections, public_government_item, source_evidence_fingerprint


def digest(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


class CyberCopyTests(unittest.TestCase):
    def test_compound_only(self):
        self.assertEqual(collapsed_source_phrases('cyber attacks', 'Cyberattacks'), [])
        self.assertIn('cyberattackscontinue', collapsed_source_phrases(
            'Cyber attacks continue', 'Cyberattackscontinue'))
        self.assertIn('attackscontinue', collapsed_source_phrases(
            'Cyber attacks continue', 'Cyber attackscontinue'))

    def test_double_hold(self):
        r = json.loads((ROOT / 'data/government_corrections.d/2026-12-20-canada-cyber.json').read_text())[0]
        text = r['reviewed_source_text']
        sha = r['reviewed_source_sha256']
        failure = 'unsupported_generated_copy_artifact'
        diag = dict(stage='summary', source_text=text, source_sha256=sha)
        attempt = dict(status='failed', error_type='ModelOutputError', error=failure,
                       source=text, source_sha256=sha)
        x = dict(id=r['id'], url=r['source_url'], source_language='en', source_text_sha256=sha,
                 text=text, classification_status='needs_review', classification_error=failure,
                 classification_diagnostics=diag, ai_announcement_attempt=attempt,
                 ai_announcement=dict(status='unverified', reason='ModelOutputError:' + failure))
        r.update(diagnostics_sha256=digest(diag), attempt_sha256=digest(attempt),
                 source_evidence_fingerprint=source_evidence_fingerprint(x))
        for change in (dict(human_reviewed=True), dict(english_summary='Edited'),
                       dict(classification_diagnostics=dict(diag, policy_denial=True)),
                       dict(ai_announcement_attempt=dict(attempt, request_number=3)),
                       dict(text='Changed'), dict(model_evaluation_hold=True)):
            held = dict(x, **change)
            before = copy.deepcopy(held)
            self.assertEqual(apply_confirmed_corrections([held], [r]), ([], [r['id']]))
            self.assertEqual(held, before)
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([x], [r]), ([r['id']], []))
        self.assertEqual(x['classification_status'], 'needs_review')
        self.assertEqual(x['ai_announcement']['status'], 'included')
        self.assertNotIn('topics', x)
        public = public_government_item(x)
        self.assertNotIn('ai_announcement_attempt', public)
        self.assertEqual(apply_confirmed_corrections([public], [r], public=True), ([r['id']], []))
