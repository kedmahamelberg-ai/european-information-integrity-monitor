import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import (SOURCE_EVIDENCE_FIELDS, apply_confirmed_corrections,
                                source_evidence_fingerprint)


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode()).hexdigest()


class HeldSummaryTests(unittest.TestCase):
    def setUp(self):
        text = 'The official department announced a grant for existing herds. ' * 8
        sha = hashlib.sha256(text.encode()).hexdigest()
        request = {'input': [{'role': 'user', 'content': text}]}
        rejected = {'short_english_summary': 'one ' * 46}
        self.item = dict(id='test', url='https://www.canada.ca/example', text=text,
                         english_translation=text, source_language='en',
                         classification_status='needs_review',
                         classification_error='unsupported_generated_copy_artifact',
                         classification_diagnostics=dict(stage='summary', source_text=text,
                            source_sha256=sha, request=request, request_sha256=digest(request),
                            rejected_output=rejected, copy_issues=[dict(field='short_english_summary',
                            artifact='summary_exceeds_45_words')]))
        self.review = dict(id='test', source_url=self.item['url'], review_origin='source_reviewed_agent',
            source_evidence_fingerprint=source_evidence_fingerprint(self.item),
            reviewed_identity={k:self.item.get(k) for k in SOURCE_EVIDENCE_FIELDS},
            reviewed_native_sha256=sha, reviewed_translation_sha256=sha,
            rejected_request_sha256=digest(request), rejected_response_sha256=digest(rejected),
            rejected_english_summary_only=True, review_scope=['english_summary'],
            copy_before={'english_summary':None}, english_summary='The department announced a grant for existing herds.')

    def test_only_summary_changes(self):
        expected = copy.deepcopy(self.item)
        expected['english_summary'] = self.review['english_summary']
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([self.item], [self.review]), (['test'], []))
            self.assertEqual(self.item, expected)

    def test_hold_on_drift(self):
        for delta in ({'human_reviewed': True}, {'source_reviewed': True}, {'source_language':'fr'},
                      {'english_summary':'Already reviewed.'}, {'text':'changed'}, {'withhold_reason':'hold'}):
            item = dict(self.item, **delta)
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([], ['test']))
        for delta in ({'stage':'translation'}, {'policy_denial':True}, {'request':{}},
                      {'rejected_output':{}}, {'copy_issues':[]}):
            item = dict(self.item, classification_diagnostics=dict(self.item['classification_diagnostics'], **delta))
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([], ['test']))

    def test_unfinished_requires_reproducible_rejection(self):
        diag = self.item['classification_diagnostics']
        diag['copy_issues'][0]['artifact'] = 'unfinished_summary_sentence'
        for ending, accepted in (('.', False), (',;', True)):
            diag['rejected_output']['short_english_summary'] = 'one ' * 35 + 'year' + ending
            self.review['rejected_response_sha256'] = digest(diag['rejected_output'])
            expected = (['test'], []) if accepted else ([], ['test'])
            self.assertEqual(apply_confirmed_corrections([self.item], [self.review]), expected)
            self.assertEqual(self.item['classification_status'], 'needs_review')
            self.assertEqual(self.item.get('english_summary'), self.review['english_summary'] if accepted else None)

    def test_multiple_artifacts_require_full_match_and_source(self):
        diag = self.item['classification_diagnostics']
        diag['rejected_output']['short_english_summary'] = 'one ' * 35 + 'year,ᲂ'
        self.review['rejected_response_sha256'] = digest(diag['rejected_output'])
        issues = [dict(field='short_english_summary', artifact=a)
                  for a in ('ᲂ', 'unfinished_summary_sentence')]
        for saved in (issues[:1], issues[1:], [], issues):
            diag['copy_issues'] = saved
            item = copy.deepcopy(self.item)
            expected = (['test'], []) if saved == issues else ([], ['test'])
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), expected)
            self.assertEqual(item['classification_diagnostics'], diag)
        diag['request']['input'][0]['content'] = 'another document'
        diag['request_sha256'] = self.review['rejected_request_sha256'] = digest(diag['request'])
        self.assertEqual(apply_confirmed_corrections([self.item], [self.review]), ([], ['test']))

    def test_literal_source_chain_at_sentence_end(self):
        from government_copy_contract import (unsupported_copy_artifacts, fused_copy_artifacts,
                                               reviewed_chain_diagnostic)
        source = 'Work at Dalvay-by-the-Sea National Historic Site is planned.'
        fields = {'short_english_summary': 'Work will begin at Dalvay-by-the-Sea.'}
        issues = [{'field':'short_english_summary', 'artifact':'Dalvay-by-the-Sea.'}]
        for check in (unsupported_copy_artifacts, fused_copy_artifacts):
            self.assertEqual(check(source, fields), [])
            for wrong in ('Other park', 'Dalvay-by-the-Seaside', 'East-Dalvay-by-the-Sea'):
                self.assertEqual(check(wrong, fields), issues)
        self.assertTrue(reviewed_chain_diagnostic(source, fields, issues))
        self.assertFalse(reviewed_chain_diagnostic(source, fields, issues * 2))
        self.assertFalse(reviewed_chain_diagnostic('Other park', fields, issues))

    def test_build_projection_keeps_only_exact_checkpoint_summary(self):
        from government_reviews import public_government_item, project_government_rows
        from government_display import display_snapshot
        self.item['text'] += ' Work at Dalvay-by-the-Sea National Historic Site.'
        text = self.item['english_translation'] = self.item['text']
        diag = self.item['classification_diagnostics']
        diag['source_text'] = diag['request']['input'][0]['content'] = text
        diag['request_sha256'] = self.review['rejected_request_sha256'] = digest(diag['request'])
        sha = hashlib.sha256(text.encode()).hexdigest()
        diag['source_sha256'] = self.review['reviewed_native_sha256'] = self.review['reviewed_translation_sha256'] = sha
        summary = self.review['english_summary'] = self.item['english_summary'] = 'Work at Dalvay-by-the-Sea.'
        first = public_government_item(self.item)
        stripped = public_government_item(first)
        self.assertNotIn('english_summary', stripped)
        for row in (first, stripped):
            result = project_government_rows([row], [self.item], [self.review])
            self.assertEqual(result, [first])
            self.assertNotIn('text', result[0])
            self.assertEqual(display_snapshot({'items': result})['items'][0]['english_summary'], summary)
        for changes in ({'url':'changed'}, {'source_revision_pending':True}, {'human_reviewed':True}):
            row = dict(stripped, **changes)
            self.assertNotIn('english_summary', project_government_rows([row], [self.item], [self.review])[0])
        self.assertEqual(project_government_rows([stripped], [], [self.review]), [stripped])
        self.assertEqual(project_government_rows([stripped], [self.item], [dict(self.review, rejected_request_sha256='wrong')]), [stripped])

    def test_additional_guard_findings_require_review_and_exact_commit(self):
        diag = self.item['classification_diagnostics']
        diag['commit'] = 'a' * 40
        diag['rejected_output']['short_english_summary'] = 'one ' * 35 + 'year,ᲂ'
        self.review['rejected_response_sha256'] = digest(diag['rejected_output'])
        issues = [dict(field='short_english_summary', artifact=a)
                  for a in ('ᲂ', 'unfinished_summary_sentence')]
        diag['copy_issues'] = issues[1:]
        change = dict(commit=diag['commit'], saved=issues[1:], current=issues)
        for proof in (None, dict(change, commit='b' * 40), dict(change, saved=[]),
                      dict(change, current=issues[:1]), change):
            review = dict(self.review, reviewed_diagnostic_change=proof)
            expected = (['test'], []) if proof == change else ([], ['test'])
            self.assertEqual(apply_confirmed_corrections([copy.deepcopy(self.item)], [review]), expected)
        diag['copy_issues'] = [dict(field='short_english_summary', artifact='other')]
        review = dict(self.review, reviewed_diagnostic_change=dict(change, saved=diag['copy_issues']))
        self.assertEqual(apply_confirmed_corrections([self.item], [review]), ([], ['test']))
