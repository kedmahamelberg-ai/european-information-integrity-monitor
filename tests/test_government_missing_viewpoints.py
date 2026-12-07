"""A declared viewpoint structure cannot discard its attributed propositions."""
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as c
import audit_government_sources as audit
import government_audit_backfill as backfill
import publish_government_audit_findings as publish
from government_reviews import apply_confirmed_corrections


class MissingViewpointTests(unittest.TestCase):
    def setUp(self):
        self.cases = json.loads((ROOT / 'tests/fixtures/armenia-missing-attributed-viewpoints.json').read_text())
        reviews = {row['id']: row for row in json.loads((ROOT / 'data/government_corrections.json').read_text())}
        for case in self.cases:
            case['correction'] = reviews[case['private_record']['id']]

    def test_known_structure_requires_attributed_records_without_inferring_security(self):
        for structure, records, invalid in [('single_viewpoint', [], True),
                ('multiple_viewpoints', [], True), ('multiple_viewpoints', [{}], True),
                ('single_viewpoint', [{}], False), ('single_viewpoint', [{}, {}], False),
                ('multiple_viewpoints', [{}, {}], False), ('unclear', [], False)]:
            item = dict(viewpoint_structure=structure, viewpoints=records, topics=[], roles=[])
            before = copy.deepcopy(item)
            self.assertEqual(bool(c.viewpoint_structure_issues(item)), invalid)
            self.assertEqual(item, before)

    def test_classifier_holds_an_empty_known_structure_before_saving_or_repeating_a_request(self):
        from test_government_topic_contract import TopicContractTests
        fixture = TopicContractTests()
        answer = fixture.classification_answer()
        answer['viewpoints'] = []
        with patch.dict(c.os.environ, OPENAI_API_KEY='test'), fixture.call_classifier(answer) as request:
            with self.assertRaisesRegex(c.TopicCoverageError, 'viewpoint_structure_without_attributed_propositions'):
                c.ask_openai('The source describes water protection and safeguards against AI misuse.')
        self.assertEqual(request.call_count, 1)
        payload = json.loads(request.call_args.args[0].data)
        self.assertIn('Non-security content', payload['input'][0]['content'])
        feedback = c.topic_repair_feedback(c.TopicCoverageError('viewpoint_structure_without_attributed_propositions'))
        self.assertIn('attributed propositions', feedback)
        self.assertIn('Do not invent', feedback)

    def test_actual_repairs_preserve_all_other_fields_and_private_failed_or_completed_inputs(self):
        for case in self.cases:
            for status in ['failed', 'completed']:
                item = copy.deepcopy(case['private_record'])
                item['ai_announcement_attempt'] = {'status': status, 'fingerprint': 'retained-' + status}
                expected = copy.deepcopy(item)
                expected.update(viewpoint_structure='single_viewpoint', viewpoints=case['correction']['viewpoints'],
                                source_text_sha256=case['correction']['source_text_sha256'])
                self.assertEqual(apply_confirmed_corrections([item], [case['correction']]), ([item['id']], []))
                self.assertEqual(item, expected)
                self.assertFalse(c.viewpoint_structure_issues(item))
                self.assertNotIn('source_reviewed', item)
                self.assertEqual(apply_confirmed_corrections([item], [case['correction']]), ([item['id']], []))
                self.assertEqual(item, expected)

    def test_signed_stale_revised_and_later_viewpoints_are_protected(self):
        case = self.cases[0]
        for field, value in [('human_reviewed', True), ('source_text_sha256', '0' * 64),
                             ('url', 'https://example.com/changed'), ('viewpoints', [{'speaker': 'Later review'}])]:
            item = {**copy.deepcopy(case['private_record']), field: value}
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [case['correction']]), ([], [item['id']]))
            self.assertEqual(item, before)

    def test_a_scoped_viewpoint_repair_cannot_change_labels_status_or_qualification(self):
        for field, value in [('topics', ['military_defence']), ('human_reviewed', True),
                             ('ai_announcement', {'status': 'included'}), ('classification_status', 'human_reviewed')]:
            case = self.cases[0]
            correction = {**copy.deepcopy(case['correction']), field: value}
            item = copy.deepcopy(case['private_record']); before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [correction]), ([], [item['id']]))
            self.assertEqual(item, before)

    def test_source_and_literal_evidence_tampering_is_held(self):
        case = self.cases[0]
        for field in ['source', 'quote']:
            review = copy.deepcopy(case['correction'])
            if field == 'source': review['reviewed_source_sha256'] = '0' * 64
            else: review['viewpoints'][0]['evidence_quote'] = 'An invented proposition that is not in the original.'
            item = copy.deepcopy(case['private_record']); before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))
            self.assertEqual(item, before)

    def test_source_auditor_retains_the_structural_finding_even_when_model_comparison_passes(self):
        case = self.cases[0]
        with patch.object(audit, 'article_text', return_value='The source describes a routine diplomatic meeting and bilateral cooperation.'), patch.object(
                audit, 'audit_model', return_value=[]), patch.object(audit, 'retain_source_evidence'):
            result = audit.audit_one(case['private_record'])
        self.assertTrue(any(x['field'] == 'viewpoints' for x in result))
        profile = json.loads((ROOT / 'config/government_source_audit_backfill.json').read_text())
        self.assertEqual(backfill.policy_hash(), profile['policy_sha256'])

    def test_zero_model_batch_still_checks_cached_and_signed_records_without_mutating_holds(self):
        item = self.cases[0]['private_record']
        signed = {**copy.deepcopy(item), 'id': 'signed-case', 'human_reviewed': True}
        items = [item, signed]
        state = {'version': 1, 'checked': {x['id']: {'fingerprint': audit.audit_fingerprint(x)} for x in items},
                 'attempted': {'held-case': {'outcome': 'evaluation_incomplete', 'fingerprint': 'retained'}},
                 'findings': {}}
        before = copy.deepcopy(state)
        with tempfile.TemporaryDirectory() as folder:
            path, report = Path(folder) / 'state.json', Path(folder) / 'report.json'
            path.write_text(json.dumps(state))
            with patch.object(audit, 'STATE', path), patch.object(audit, 'REPORT', report), patch.object(
                    audit, 'fetch_snapshot', return_value={'items': items}), patch.object(
                    audit, 'audit_one') as model, patch.object(sys, 'argv', ['audit_government_sources.py']), patch('sys.stdout', new_callable=io.StringIO):
                audit.main(); first = json.loads(report.read_text()); audit.main()
            saved = json.loads(path.read_text()); latest = json.loads(report.read_text())
        model.assert_not_called()
        self.assertEqual(saved['checked'], before['checked'])
        self.assertEqual(saved['attempted'], before['attempted'])
        self.assertEqual(saved['findings'], before['findings'])
        self.assertEqual(set(first['newly_viewpoint_flagged_ids']), {item['id'], signed['id']})
        self.assertEqual(latest['newly_viewpoint_flagged_ids'], [])
        self.assertEqual(latest['viewpoint_integrity']['checked_records'], 2)
        self.assertTrue(latest['viewpoint_integrity']['findings'][signed['id']]['human_reviewed'])
        self.assertFalse(latest['viewpoint_integrity']['source_review_complete'])
        self.assertEqual(latest['viewpoint_integrity']['model_requests'], 0)
        self.assertTrue(signed['human_reviewed'])

    def test_semantically_unclear_source_needs_review_but_is_not_automatically_relabelled(self):
        before = copy.deepcopy(self.cases[1]['private_record'])
        self.assertEqual(before['viewpoint_structure'], 'unclear')
        report = audit.viewpoint_integrity([before])
        self.assertEqual(report['findings'], {})
        self.assertEqual(before, self.cases[1]['private_record'])

    def test_existing_source_issue_and_cached_invariant_are_reported_once(self):
        item = self.cases[0]['private_record']
        finding = audit.viewpoint_integrity([item])['findings']
        source = copy.deepcopy(finding)
        source[item['id']]['status'] = 'source_unverified'
        before = copy.deepcopy(source)
        combined = audit.combine_audit_findings(source, finding)
        self.assertEqual(len(combined[item['id']]['issues']), 1)
        self.assertEqual(combined[item['id']]['status'], 'source_unverified')
        self.assertEqual(source, before)

    def test_existing_issue_and_summary_report_cached_candidates_without_a_model_batch(self):
        item = self.cases[0]['private_record']
        check = audit.viewpoint_integrity([item])
        with tempfile.TemporaryDirectory() as folder:
            report, summary = Path(folder) / 'report.json', Path(folder) / 'summary.md'
            report.write_text(json.dumps({'checked_total': 6062, 'newly_attempted_ids': [],
                'newly_viewpoint_flagged_ids': [item['id']], 'viewpoint_integrity': check,
                'open_candidate_findings': check['findings']}))
            with patch.object(publish, 'REPORT', report), patch.object(publish, 'find_existing_issue', return_value=None), patch.object(
                    publish, 'github', return_value={'html_url':'https://github.com/example/issues/1'}) as github, patch.dict(
                    c.os.environ, GITHUB_REPOSITORY='owner/repo', GITHUB_RUN_ID='123', GITHUB_STEP_SUMMARY=str(summary)), patch('sys.stdout', new_callable=io.StringIO) as output:
                publish.main()
            github.assert_called_once()
            self.assertIn('viewpoints', github.call_args.args[2]['body'])
            self.assertIn(item['id'], output.getvalue())
            self.assertIn('Viewpoint structure consistency: 1 records checked', summary.read_text())


if __name__ == '__main__': unittest.main()
