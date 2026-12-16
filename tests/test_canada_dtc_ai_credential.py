"""The Canada DTC appointment is not an announcement of an AI project."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

from collect_government_news import ModelOutputError, validate_ai_announcement_output
from government_copy_contract import ai_quote_only_credential
from government_reviews import apply_confirmed_corrections


class CanadaDtcAiCredentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.correction = json.loads((ROOT / 'data/government_corrections.d/'
            '2026-12-11-canada-dtc-ai-credential.json').read_text())[0]
        cls.source = cls.correction['reviewed_source_text']
        cls.before = cls.correction['ai_announcement_before']
        cls.row = {
            'id': cls.correction['id'],
            'url': cls.correction['source_url'],
            'title': 'Digital Transformation Canada appoints Diederik van Liere as Chief Product and Technology Officer',
            'published_at': '2026-12-03T05:00:00+00:00',
            'source_text_sha256': cls.correction['reviewed_source_sha256'],
            'classification_status': 'needs_review',
            'classification_error': 'invalid_focused_ai_evidence_or_copy',
            'ai_announcement': cls.before,
        }

    def test_only_personnel_credential_evidence_is_held(self):
        self.assertTrue(ai_quote_only_credential(
            self.source, self.before['evidence_quote']))
        answer = {'substantive': True, **{
            key: self.before[key] for key in ('evidence_quote', 'headline', 'summary')}}
        with self.assertRaisesRegex(
            ModelOutputError, 'ai_announcement_evidence_only_personnel_credential'):
            validate_ai_announcement_output(self.source, answer)
        source_with_project = self.source + ' DTC will launch an AI service for hiring.'
        self.assertFalse(ai_quote_only_credential(
            source_with_project, self.before['evidence_quote']))
        proposed_use = 'An expert in public services will use AI to match applicants.'
        self.assertFalse(ai_quote_only_credential(proposed_use, proposed_use))

    def test_exact_source_review_excludes_ai_without_lifting_hold(self):
        row = copy.deepcopy(self.row)
        self.assertEqual(apply_confirmed_corrections(
            [row], [self.correction]), ([row['id']], []))
        self.assertEqual(row['ai_announcement'],
                         {'status': 'excluded', 'reason': 'personnel_expertise_only'})
        for key in self.row:
            if key != 'ai_announcement':
                self.assertEqual(row[key], self.row[key])
        again = copy.deepcopy(row)
        self.assertEqual(apply_confirmed_corrections(
            [row], [self.correction]), ([row['id']], []))
        self.assertEqual(row, again)

    def test_changed_source_and_signed_review_cannot_be_overwritten(self):
        for change in ({'source_text_sha256': 'f' * 64},
                       {'human_reviewed': True},
                       {'classification_status': 'provisional'},
                       {'source_revision_pending': True}):
            with self.subTest(change=change):
                row = {**copy.deepcopy(self.row), **change}
                before = copy.deepcopy(row)
                self.assertEqual(apply_confirmed_corrections(
                    [row], [self.correction]), ([], [row['id']]))
                self.assertEqual(row, before)


if __name__ == '__main__':
    unittest.main()
