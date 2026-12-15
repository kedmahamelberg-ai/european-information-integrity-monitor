import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as gov
from government_reviews import apply_confirmed_corrections


class Attribution(unittest.TestCase):
    def setUp(self):
        self.fix = json.loads((ROOT / 'data/government_corrections.d/2026-12-15-swiss-guidelines.json').read_text())[0]

    def test_recipient_does_not_author_revision(self):
        original = self.fix['reviewed_source_text']
        before = self.fix['ai_announcement_before']
        with self.assertRaisesRegex(gov.ModelOutputError, 'briefing_recipient_as_author'):
            gov.validate_ai_announcement_output(original, dict(before, substantive=True))
        after = self.fix['ai_announcement']
        self.assertEqual(gov.validate_ai_announcement_output(original, dict(after, substantive=True)), after)

    def test_only_exact_completed_attempt(self):
        r = self.fix
        item = dict(r['reviewed_identity'], id=r['id'], classification_status='needs_review',
                    classification_error='unsupported_generated_copy_artifact',
                    source_text_sha256=r['reviewed_source_sha256'], text=r['reviewed_source_text'],
                    ai_announcement=r['ai_announcement_before'],
                    ai_announcement_attempt=dict(status='completed',source_sha256=r['reviewed_source_sha256']))
        for change in (dict(human_reviewed=True),dict(text='changed'),dict(source_text_sha256=None),
                       dict(ai_announcement_attempt={'status':'failed'}),dict(source_revision_pending=True),
                       dict(classification_diagnostics={'policy_denial':True})):
            self.assertEqual(apply_confirmed_corrections([{**item,**change}], [r])[0], [])
        expected = dict(item,ai_announcement=r['ai_announcement'])
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item],[r]),([r['id']],[]))
            self.assertEqual(item, expected)
