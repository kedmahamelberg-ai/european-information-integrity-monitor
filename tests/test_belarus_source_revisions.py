"""Recent same-URL revisions are new pinned inputs, never failure replays."""
import copy
import datetime as dt
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from government_source_revisions import probe_recent_belarus,staged_native
from government_reviews import apply_confirmed_corrections,public_government_item
from government_copy_contract import unsupported_copy_artifacts
import collect_government_news as collector


class BelarusSourceRevisions(unittest.TestCase):
    now=dt.datetime(2026,12,8,14,tzinfo=dt.timezone.utc)
    def item(self,**changes):
        return {'id':'BY-source','country_code':'BY','url':'https://president.gov.by/ru/events/example',
            'title':'Official speech','published_at':'2026-12-08T05:58:22+00:00',
            'source_text_chars':513,'classification_status':'provisional',
            'human_reviewed':False,'topics':[],'english_summary':'An upcoming speech.',
            'ai_announcement':{'status':'excluded','reason':'no_explicit_ai_reference'},
            'ai_announcement_review_version':1,
            'translation_checkpoint':{'paid-old-chunk':{'english_translation':'Old completed input'}},**changes}

    def test_expanded_notice_queues_once_preserving_old_source_decisions_and_paid_pins(self):
        item=self.item();old=copy.deepcopy(item);metadata={};native='Complete revised speech. '*230
        with patch.object(collector,'ask_openai') as provider:
            result=probe_recent_belarus([item],metadata,self.now,lambda x:native)
        provider.assert_not_called();self.assertEqual(result['staged_ids'],[item['id']])
        sha=hashlib.sha256(native.encode()).hexdigest()
        proof=item['translation_checkpoint']['source_revision_history'][sha]
        self.assertEqual(proof['previous_item'],{k:v for k,v in old.items() if k!='translation_checkpoint'})
        self.assertEqual(item['translation_checkpoint']['paid-old-chunk'],old['translation_checkpoint']['paid-old-chunk'])
        self.assertEqual(item['classification_status'],'pending_classification')
        self.assertEqual(staged_native(item),native)
        self.assertEqual(probe_recent_belarus([item],metadata,self.now,lambda x:self.fail('replayed'))['staged_ids'],[])
        self.assertNotIn('english_summary',public_government_item(item))
        with patch.object(collector,'fetch') as network:
            self.assertEqual(collector.article_text(item),native)
        network.assert_not_called()

    def test_exact_native_and_identity_are_bound_before_model_work(self):
        item=self.item();probe_recent_belarus([item],{},self.now,lambda x:'Complete source. '*400)
        for field,value in [('text','Substituted source'),('url','https://president.gov.by/ru/events/other'),
                            ('source_revision_sha256','different')]:
            altered=copy.deepcopy(item);altered[field]=value
            with self.assertRaises(RuntimeError):staged_native(altered)

    def test_failed_or_denied_inputs_are_never_fetched_requeued_or_changed(self):
        for changes in [{'classification_status':'needs_review','classification_error':'unsupported_generated_copy_artifact'},
                        {'classification_diagnostics':{'policy_denial':True}},
                        {'classification_error':'http_400_invalid_prompt'},
                        {'ai_announcement_attempt':{'status':'failed','source':'Pinned failed input'}},
                        {'ai_announcement_attempt':{'status':'started'}},
                        {'ai_announcement':{'status':'unverified','reason':'held_model_failure'}}]:
            item=self.item(**changes);old=copy.deepcopy(item)
            result=probe_recent_belarus([item],{},self.now,lambda x:self.fail('held source fetched'))
            self.assertEqual(item,old);self.assertEqual(result['staged_ids'],[])

    def test_reviewed_fields_are_preserved_while_changed_source_is_held(self):
        for field in ('human_reviewed','source_reviewed'):
            item=self.item(**{field:True});old=copy.deepcopy(item)
            r=probe_recent_belarus([item],{},self.now,lambda x:'New full source. '*400)
            self.assertEqual(r['staged_ids'],[]);self.assertEqual(r['protected_changed_ids'],[item['id']])
            for key,value in old.items():
                if key!='translation_checkpoint':self.assertEqual(item[key],value)
            self.assertEqual(item['translation_checkpoint']['paid-old-chunk'],old['translation_checkpoint']['paid-old-chunk'])
            self.assertIsNone(staged_native(item))

    def test_unchanged_sources_establish_baseline_without_reclassification(self):
        item=self.item();before=copy.deepcopy(item);metadata={};source='a'*513
        for _ in range(2):
            self.assertEqual(probe_recent_belarus([item],metadata,self.now,lambda x:source)['staged_ids'],[])
            self.assertEqual(item,before)
        r=probe_recent_belarus([item],metadata,self.now,lambda x:'b'*513)
        self.assertEqual(r['staged_ids'],[item['id']])

    def test_lookback_cap_and_round_robin_do_not_advance_collection_cursors(self):
        rows=[self.item(id=str(i)) for i in range(3)]+[self.item(id='old',published_at='2026-12-01T12:00:00+00:00')]
        metadata={};first=probe_recent_belarus(rows,metadata,self.now,lambda x:'a'*513,max_items=1)
        second=probe_recent_belarus(rows,metadata,self.now,lambda x:'a'*513,max_items=1)
        self.assertEqual(first['checked_ids'],['0']);self.assertEqual(second['checked_ids'],['1'])
        self.assertNotIn('old',metadata['recent_revision_checks']);self.assertNotIn('source_cursors',metadata)

    def test_network_failure_does_not_change_item_or_become_a_successful_baseline(self):
        item=self.item();before=copy.deepcopy(item);metadata={}
        def fail(_):raise RuntimeError('Source unavailable')
        r=probe_recent_belarus([item],metadata,self.now,fail)
        self.assertEqual(item,before);self.assertEqual(r['errors'],[{'id':item['id'],'error':'RuntimeError'}])
        self.assertNotIn('source_sha256',metadata['recent_revision_checks'][item['id']])

    def test_completed_new_translation_and_old_failure_pins_remain_private(self):
        item=self.item();probe_recent_belarus([item],{},self.now,lambda x:'Full source. '*400)
        before=copy.deepcopy(item['translation_checkpoint']);item['english_translation']='Complete new translation.'
        collector.finish_translation_checkpoint(item)
        for key,value in before.items():self.assertEqual(item['translation_checkpoint'][key],value)
        self.assertEqual(item['translation_checkpoint']['completed_source_revision']['english_translation'],item['english_translation'])
        self.assertNotIn('translation_checkpoint',public_government_item(item))

    def test_old_review_cannot_clear_a_new_revision_or_its_private_evidence(self):
        item=self.item(source_text_sha256='old-hash');probe_recent_belarus([item],{},self.now,lambda x:'New source. '*400)
        before=copy.deepcopy(item)
        correction={'id':item['id'],'review_origin':'source_reviewed_agent','reviewed_source_sha256':'old-hash',
                    'source_text_sha256':'old-hash','english_summary':'Old reviewed summary','resolves_classification_error':'old-error'}
        self.assertEqual(apply_confirmed_corrections([item],[correction]),([],[item['id']]))
        self.assertEqual(item,before)

    def test_joined_conjunctions_are_held_but_real_names_and_literal_source_text_remain(self):
        for bad in ['regionalcybersecurity,andIceland’saccess,toinformation','andCanada faces pressure.']:
            self.assertTrue(unsupported_copy_artifacts('',{'short_english_summary':bad}))
            self.assertFalse(unsupported_copy_artifacts(bad,{'short_english_summary':bad}))
        for good in ['Andorra and Iceland cooperate.','Anderson and Andreev attended.','The company 23andMe.']:
            self.assertFalse(unsupported_copy_artifacts('',{'short_english_summary':good}))

    def test_checker_only_runs_in_normal_selected_belarus_collection(self):
        code=(ROOT/'scripts/collect_government_news.py').read_text()
        self.assertIn("if not args.discovery_only and any(source['iso2']=='BY' for source in selected_sources):",code)
        self.assertIn('selected_sources=[] if args.classify_only else matching_sources',code)


if __name__=='__main__':unittest.main()
