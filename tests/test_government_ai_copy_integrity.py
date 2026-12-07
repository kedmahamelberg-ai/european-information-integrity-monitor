"""Cached AI headlines remain checked when the historical model batch is empty."""
import copy
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import audit_government_sources as audit
import government_audit_backfill as backfill
import publish_government_audit_findings as publish


class AICopyIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads((ROOT / 'tests/fixtures/iceland-ai-grant-invitation-headline.json').read_text())
        self.before = self.fixture['private_record']
        self.after = copy.deepcopy(self.before)
        self.after['ai_announcement'] = self.fixture['correction']['ai_announcement']
        self.ident = self.before['id']

    def test_exact_published_case_is_flagged_even_though_pinned_model_fingerprint_is_unchanged(self):
        original = copy.deepcopy(self.before)
        self.assertEqual(audit.audit_fingerprint(self.before), audit.audit_fingerprint(self.after))
        self.assertEqual(audit.record_fingerprint(self.before), audit.record_fingerprint(self.after))
        with patch.object(audit, 'audit_model') as model:
            old = audit.ai_copy_integrity([self.before])
            fixed = audit.ai_copy_integrity([self.after])
        model.assert_not_called()
        self.assertEqual(old['checked_announcements'], 1)
        self.assertEqual(list(old['findings']), [self.ident])
        self.assertEqual(old['findings'][self.ident]['issues'][0]['field'], 'ai_announcement.headline')
        self.assertFalse(old['source_review_complete'])
        self.assertEqual(old['model_requests'], 0)
        self.assertEqual(fixed['findings'], {})
        self.assertEqual(self.before, original)

    def test_zero_model_batch_still_reports_new_copy_candidate_without_releasing_held_requests(self):
        held = json.loads((ROOT / 'tests/fixtures/government-audit-http400-held-records.json').read_text())
        state = copy.deepcopy(held)
        state.pop('items')
        state['checked'][self.ident] = {'fingerprint': audit.audit_fingerprint(self.before)}
        baseline = copy.deepcopy(state)
        with tempfile.TemporaryDirectory() as folder:
            path, report = Path(folder) / 'state.json', Path(folder) / 'report.json'
            path.write_text(json.dumps(state))
            with patch.object(audit, 'STATE', path), patch.object(audit, 'REPORT', report), patch.object(
                    audit, 'fetch_snapshot', return_value={'items': held['items'] + [self.before]}), patch.object(
                    audit, 'audit_one') as model, patch.object(sys, 'argv', ['audit_government_sources.py']):
                audit.main()
                first = json.loads(report.read_text())
                audit.main()
            model.assert_not_called()
            saved = json.loads(path.read_text())
            latest = json.loads(report.read_text())
        for field in ['checked', 'attempted', 'findings']:
            self.assertEqual(saved[field], baseline[field])
        self.assertEqual(first['newly_attempted_ids'], [])
        self.assertEqual(first['newly_ai_copy_flagged_ids'], [self.ident])
        self.assertEqual(latest['newly_ai_copy_flagged_ids'], [])
        self.assertIn(self.ident, latest['open_candidate_findings'])
        self.assertEqual(latest['ai_copy_integrity']['checked_announcements'], 1)
        profile = json.loads((ROOT / 'config/government_source_audit_backfill.json').read_text())
        self.assertEqual(backfill.policy_hash(), profile['policy_sha256'])

    def test_copy_candidate_does_not_replace_a_provider_failure_or_mutate_a_signed_record(self):
        item = {**copy.deepcopy(self.before), 'human_reviewed': True}
        unchanged = copy.deepcopy(item)
        copy_findings = audit.ai_copy_integrity([item])['findings']
        source = {self.ident: {'status': 'evaluation_incomplete',
                  'issues': [{'field': 'audit_evaluation', 'kind': 'audit_processing',
                              'evidence': 'HTTP400', 'explanation': 'Held original request.'}]}}
        original = copy.deepcopy(source)
        combined = audit.combine_audit_findings(source, copy_findings)
        self.assertEqual(combined[self.ident]['status'], 'evaluation_incomplete')
        self.assertEqual(len(combined[self.ident]['issues']), 2)
        self.assertEqual(source, original)
        self.assertEqual(item, unchanged)

    def test_nonincluded_or_firm_awards_are_not_new_candidates(self):
        firm = copy.deepcopy(self.before)
        firm['ai_announcement']['summary'] = 'The government awarded grants for AI projects.'
        excluded = {**self.before, 'ai_announcement': {'status': 'excluded', 'reason': 'incidental_ai_reference'}}
        report = audit.ai_copy_integrity([firm, excluded, {'id': 'no-ai'}])
        self.assertEqual(report['checked_announcements'], 1)
        self.assertEqual(report['findings'], {})

    def test_existing_issue_and_job_summary_include_new_copy_candidates_without_a_model_attempt(self):
        integrity = audit.ai_copy_integrity([self.before])
        with tempfile.TemporaryDirectory() as folder:
            report, summary = Path(folder) / 'report.json', Path(folder) / 'summary.md'
            report.write_text(json.dumps({'checked_total': 6062, 'newly_attempted_ids': [],
                'newly_ai_copy_flagged_ids': [self.ident], 'ai_copy_integrity': integrity,
                'open_candidate_findings': integrity['findings']}))
            with patch.object(publish, 'REPORT', report), patch.object(
                    publish, 'find_existing_issue', return_value=None), patch.object(
                    publish, 'github', return_value={'html_url': 'https://github.com/example/issues/1'}) as github, patch.dict(
                    os.environ, GITHUB_REPOSITORY='owner/repo', GITHUB_RUN_ID='123',
                    GITHUB_STEP_SUMMARY=str(summary)), patch('sys.stdout', new_callable=io.StringIO) as output:
                publish.main()
            github.assert_called_once()
            self.assertIn('ai_announcement.headline', github.call_args.args[2]['body'])
            self.assertIn(self.ident, output.getvalue())
            self.assertIn('1 included announcements checked', summary.read_text())
            self.assertIn('not original-source or qualification approval', summary.read_text())


if __name__ == '__main__':
    unittest.main()
