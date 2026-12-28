import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import audit_government_sources as audit
import government_audit_backfill as backfill


class AuditBackfillTests(unittest.TestCase):
    def test_donnacona_literal_spelling_is_bound_to_exact_record_and_objection(self):
        fixture = json.loads((Path(__file__).parent / "fixtures/donnacona-nov17.json").read_text())
        item, issue = fixture["item"], fixture["issue"]
        self.assertIn("metamphetamine", item["evidence_quote"])
        self.assertIn("methamphetamine", item["english_summary"])
        self.assertTrue(audit.source_reviewed_nonfinding(item, issue))
        for name in ("source_text_sha256", "english_summary", "evidence_quote", "url"):
            self.assertFalse(audit.source_reviewed_nonfinding(dict(item, **{name:"changed"}), issue))
        self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, explanation="Different allegation")))


    def setUp(self):
        self.items=[{'id':str(i),'country_code':'US','url':f'https://example.test/{i}',
                     'published_date':'2026-12-05','classification_status':'provisional',
                     'english_summary':'A saved statement.','topics':[],'relevance':'not_related'}
                    for i in range(7)]
        self.profile={'version':1,'cohort':'owner-reviewed-history','enabled':True,
            'initial_item_count':7,'initial_ids_sha256':backfill.ids_hash([x['id'] for x in self.items]),
            'policy_sha256':backfill.policy_hash(),'max_items_per_run':5,
            'time_budget_seconds':300,'reserve_seconds':120}

    def test_cohort_is_pinned_and_cannot_silently_expand_or_reset_policy(self):
        state={};cohort=backfill.pin_cohort(self.profile,state,self.items)
        self.assertEqual(len(cohort['ids']),7)
        self.assertEqual(backfill.pin_cohort(self.profile,state,self.items+[{'id':'new'}]),cohort)
        with self.assertRaisesRegex(RuntimeError,'changed before'):
            backfill.pin_cohort(self.profile,{},self.items[:-1])
        with patch.object(backfill,'policy_hash',return_value='new-policy'):
            with self.assertRaisesRegex(RuntimeError,'policy changed'):
                backfill.pin_cohort(self.profile,state,self.items)

    def test_processed_ids_and_open_findings_never_imply_a_completed_review(self):
        cohort={'ids':[i['id'] for i in self.items]}
        state={'checked':{i['id']:{'fingerprint':audit.audit_fingerprint(i)} for i in self.items},
               'findings':{'0':{'status':'candidate_requires_source_review'}}}
        result=backfill.progress(cohort,self.items,state)
        self.assertTrue(result['comparison_complete']);self.assertFalse(result['review_complete'])
        self.assertEqual(result['unresolved_finding_ids'],['0'])
        state['findings']={};held=copy.deepcopy(self.items);held[0]['classification_status']='needs_review'
        self.assertFalse(backfill.progress(cohort,held,state)['review_complete'])
        self.assertFalse(backfill.progress(cohort,self.items[:-1],state)['review_complete'])

    def test_retired_id_needs_one_clean_current_identical_cohort_member(self):
        item = self.items[0]
        row = dict(fingerprint=audit.audit_fingerprint(item), source_url=item['url'], issue_count=0)
        state = {'checked':{'old':dict(row), '0':dict(row)}, 'findings':{}}
        cohort = {'ids':['old','0']}
        def report(items=None):
            return backfill.progress(cohort, [item] if items is None else items, state)
        result = report()
        self.assertEqual(result['reconciled_duplicate_ids'], {'old':'0'})
        self.assertEqual(result['current_comparisons'], 1)
        self.assertTrue(result['comparison_complete'])
        self.assertEqual(result['absent_ids'], ['old'])
        self.assertEqual(report([item, dict(item, id='other')])['missing_ids'], ['old'])
        self.assertFalse(report([dict(item, english_summary='Changed')])['review_complete'])
        for key, value in [('source_url','other'), ('fingerprint','stale'), ('issue_count',1)]:
            with patch.dict(state['checked']['old'], {key:value}):
                self.assertEqual(report()['missing_ids'], ['old'])
        for ident in cohort['ids']:
            with patch.dict(state['findings'], {ident:{'status':'source_unverified'}}):
                self.assertFalse(report()['review_complete'])
                self.assertEqual(report()['comparison_blockers'], {'missing':['old']})
        self.assertEqual(cohort['ids'], ['old','0'])

    def test_large_run_resumes_checkpoint_without_replaying_ids_or_models(self):
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);profile=folder/'profile.json';profile.write_text(json.dumps(self.profile))
            state=folder/'state.json';report=folder/'report.json'
            with patch.object(backfill,'PROFILE',profile),patch.object(audit,'STATE',state), \
                 patch.object(audit,'REPORT',report),patch.object(audit,'fetch_snapshot',return_value={
                    'as_of':'2026-12-05T14:00:00Z','items':self.items}), \
                 patch.object(audit,'audit_one',return_value=[]) as model, \
                 patch.object(sys,'argv',['backfill','--limit','2']):
                backfill.main();first=json.loads(report.read_text())
                self.assertEqual(len(first['newly_attempted_ids']),5)
                self.assertEqual(len(set(first['newly_attempted_ids'])),5)
                self.assertEqual(model.call_count,5)
                backfill.main();second=json.loads(report.read_text())
                self.assertEqual(model.call_count,7)
                self.assertEqual(second['historical_backfill']['current_comparisons'],7)
                backfill.main();self.assertEqual(model.call_count,7)

    def test_deadline_never_marks_planned_unstarted_records_as_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            state=Path(folder)/'state.json';report=Path(folder)/'report.json'
            with patch.object(audit,'STATE',state),patch.object(audit,'REPORT',report), \
                 patch.object(audit,'fetch_snapshot',return_value={'as_of':'now','items':self.items}), \
                 patch.object(audit,'audit_one') as model, \
                 patch.object(sys,'argv',['audit','--limit','3']), \
                 patch.dict(os.environ,{'GOVERNMENT_AUDIT_STOP_STARTING_AT':'2020-01-01T00:00:00+00:00'}):
                audit.main()
            model.assert_not_called()
            self.assertEqual(json.loads(report.read_text())['newly_attempted_ids'],[])
            self.assertEqual(json.loads(state.read_text())['checked'],{})

    def test_mutating_reader_does_not_change_cohort_counts_or_repeat_models(self):
        items=[dict(item,country_code='IT') for item in self.items]
        original=copy.deepcopy(items)
        def reader(working):
            working['published_at']='2026-12-05T12:00:00+00:00'
            working['source_text_sha256']='retrieved-metadata'
            return 'A complete Italian government communiqué. ' * 4
        with tempfile.TemporaryDirectory() as folder:
            folder=Path(folder);profile=folder/'profile.json';profile.write_text(json.dumps(self.profile))
            state=folder/'state.json';report=folder/'report.json'
            with patch.object(backfill,'PROFILE',profile),patch.object(audit,'STATE',state), \
                 patch.object(audit,'REPORT',report),patch.object(audit,'fetch_snapshot',return_value={
                    'as_of':'2026-12-05T14:00:00Z','items':items}), \
                 patch.object(audit,'article_text',side_effect=reader), \
                 patch.object(audit,'audit_model',return_value=[]) as model, \
                 patch.object(sys,'argv',['backfill','--limit','2']):
                backfill.main();backfill.main();backfill.main()
            result=json.loads(report.read_text())
            self.assertEqual(items,original)
            self.assertEqual(model.call_count,7)
            self.assertEqual(result['current_fingerprint_checked'],7)
            self.assertEqual(result['historical_backfill']['current_comparisons'],7)
            self.assertTrue(result['historical_backfill']['comparison_complete'])


if __name__=='__main__':unittest.main()
