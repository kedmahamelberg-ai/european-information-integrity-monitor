"""Preserve useful provider failures without exposing text or replaying inputs."""
import copy
import datetime as dt
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import audit_government_sources as audit
import government_audit_backfill as backfill


class AuditHTTPDiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.source = 'The complete official source describes a routine policy.'
        self.item = {'id': 'case', 'country_code': 'XX',
                     'url': 'https://example.gov/release', 'title': 'Official policy',
                     'english_summary': 'Routine policy.', 'topics': [],
                     'relevance': 'not_related', 'classification_status': 'provisional'}

    def rejected(self, body, headers=None, status=400):
        return HTTPError('https://api.openai.com/v1/responses', status,
                         'Rejected', headers or {}, io.BytesIO(body))

    def evaluate(self, rejection):
        with patch.dict(os.environ, OPENAI_API_KEY='sk-test-private-credential'), patch.object(
                audit.urllib.request, 'urlopen', side_effect=rejection) as request:
            with self.assertRaises(audit.AuditEvaluationError) as failed:
                audit.audit_model(self.source, self.item)
        self.assertEqual(request.call_count, 1)
        return failed.exception, request.call_args.args[0]

    def test_exact_request_and_source_are_bound_without_echoing_provider_message(self):
        message = 'Private source passage sk-test-private-credential flagged by safety policy.'
        body = json.dumps({'error': {'code': 'invalid_prompt',
            'type': 'invalid_request_error', 'param': 'input[1].content', 'message': message}}).encode()
        error = self.rejected(body, {'x-request-id': 'req_known-trace'})
        failed, request = self.evaluate(error)
        d = failed.diagnostics
        self.assertEqual(str(failed), 'Audit API HTTP 400')
        self.assertEqual(d['request_sha256'], hashlib.sha256(request.data).hexdigest())
        self.assertEqual(d['source_sha256'], hashlib.sha256(self.source.encode()).hexdigest())
        self.assertEqual(d['record_fingerprint'], audit.record_fingerprint(self.item))
        self.assertEqual(d['provider_code'], 'invalid_prompt')
        self.assertEqual(d['provider_type'], 'invalid_request_error')
        self.assertEqual(d['provider_param'], 'input[1].content')
        self.assertEqual(d['provider_request_id'], 'req_known-trace')
        self.assertTrue(d['policy_denial'])
        self.assertFalse(d['input_too_large'])
        self.assertEqual(d['provider_body_prefix_sha256'], hashlib.sha256(body).hexdigest())
        self.assertNotIn(message, json.dumps(d))
        self.assertNotIn('sk-test-private-credential', json.dumps(d))
        self.assertNotIn(self.source, json.dumps(d))
        self.assertTrue(error.fp.closed)
        payload = json.loads(request.data)
        self.assertEqual(payload['max_output_tokens'], 2500)
        self.assertEqual(json.loads(payload['input'][1]['content'])['full_official_article'], self.source)

    def test_untrusted_or_credential_identifiers_are_not_retained(self):
        body = json.dumps({'error': {'code': 'sk-test-private-credential',
            'type': 'Private source text', 'param': 'Authorization.bearer',
            'message': 'Invalid schema for response format; private source text.'}}).encode()
        failed, _ = self.evaluate(self.rejected(body, {'x-request-id': 'req_sk-test-private-credential'}))
        self.assertTrue(failed.diagnostics['schema_rejection'])
        for field in ['provider_code', 'provider_type', 'provider_param', 'provider_request_id']:
            self.assertNotIn(field, failed.diagnostics)
        self.assertNotIn('private source text', json.dumps(failed.diagnostics))

    def test_oversized_and_non_json_responses_are_bounded_and_never_saved(self):
        for body in [b'<html>private upstream response</html>', b'x' * 40_000,
                     b'{"error":[]}', b'{"error":{"code":123,"param":[]}}']:
            with self.subTest(length=len(body)):
                error = self.rejected(body)
                original_read = error.read
                with patch.object(error, 'read', wraps=original_read) as reader:
                    failed, _ = self.evaluate(error)
                reader.assert_called_once_with(16_385)
                d = failed.diagnostics
                self.assertEqual(d['provider_body_bytes_read'], min(len(body), 16_385))
                self.assertEqual(d['provider_body_truncated'], len(body) > 16_384)
                self.assertNotIn('provider_code', d)
                self.assertNotIn('private upstream response', json.dumps(d))
                self.assertTrue(error.fp.closed)

    def test_body_read_failure_keeps_original_http_failure_and_one_call(self):
        error = self.rejected(b'')
        with patch.object(error, 'read', side_effect=OSError('private transport detail')):
            failed, _ = self.evaluate(error)
        self.assertEqual(failed.diagnostics['http_status'], 400)
        self.assertTrue(failed.diagnostics['provider_body_read_failed'])
        self.assertNotIn('private transport detail', json.dumps(failed.diagnostics))

    def test_rejection_persists_as_evaluation_hold_and_is_not_replayed(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder) / 'state.json'
            report = Path(folder) / 'report.json'
            denial = self.rejected(b'{"error":{"code":"invalid_request_error","param":"input"}}')
            def evaluate(item):
                return audit.audit_model(self.source, item)
            with patch.object(audit, 'STATE', state), patch.object(audit, 'REPORT', report), patch.object(
                    audit, 'fetch_snapshot', return_value={'items': [self.item]}), patch.object(
                    audit, 'audit_one', side_effect=evaluate), patch.dict(
                    os.environ, OPENAI_API_KEY='sk-test-private-credential'), patch.object(
                    audit.urllib.request, 'urlopen', side_effect=denial) as calls, patch.object(
                    sys, 'argv', ['audit_government_sources.py', '--limit', '1']):
                audit.main()
                first = json.loads(state.read_text())
                audit.main()
            self.assertEqual(calls.call_count, 1)
            after = json.loads(state.read_text())
            self.assertEqual(first['attempted'], after['attempted'])
            finding = after['findings']['case']
            self.assertEqual(finding['status'], 'evaluation_incomplete')
            self.assertEqual(finding['issues'][0]['kind'], 'audit_processing')
            self.assertEqual(finding['diagnostics']['provider_param'], 'input')
            self.assertNotIn('case', after['checked'])

    def test_diagnostics_change_never_resets_policy_or_existing_real_failure_holds(self):
        root = Path(__file__).resolve().parents[1]
        profile = json.loads((root / 'config/government_source_audit_backfill.json').read_text())
        self.assertEqual(backfill.policy_hash(), profile['policy_sha256'])
        fixture = json.loads((root / 'tests/fixtures/government-audit-http400-held-records.json').read_text())
        original = copy.deepcopy(fixture)
        now = dt.datetime.now(dt.timezone.utc)
        self.assertEqual(audit.select_batch(fixture['items'], fixture['checked'],
            fixture['attempted'], 15, now, findings=fixture['findings']), [])
        self.assertEqual(fixture, original)


if __name__ == '__main__':
    unittest.main()
