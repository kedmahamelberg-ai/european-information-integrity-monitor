"""One inspected translation chunk is replaced; no rejected request is replayed."""
import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import collect_government_news as collector
import government_translation_repairs as repairer
from government_reviews import source_evidence_fingerprint


class ReviewedTranslationChunkTests(unittest.TestCase):
    def fixture(self):
        review=copy.deepcopy(json.loads((ROOT/'data/government_translation_overrides.json').read_text())[0])
        source=review['native_source'];sha=review['source_text_sha256']
        cp={'translation-plan-sentence-v1:'+sha:{'boundary_policy':'sentence-v1'}}
        for i,chunk in enumerate(collector.translation_chunks(source,sentence_boundaries=True)[:3]):
            key=hashlib.sha256(('gpt-6-luna\ntranslation-v2\n'+chunk).encode()).hexdigest()
            # Synthetic accepted outputs; private production checkpoints never
            # become public regression fixtures.
            cp[key]={'english_translation':'Accepted completed section '+str(i+1)+'.',
                     'short_english_summary':'Accepted summary.'}
        item={'id':review['id'],'url':review['source_url'],'title':'Same official speech',
              'country_code':'SM','published_at':'2026-09-30T22:00:00+00:00',
              'source_text_sha256':sha,'source_text_chars':len(source),'translated_text_chars':498,
              'source_revision_pending':True,'source_revision_sha256':sha,
              'source_documents':review['documents'],'classification_status':'needs_review',
              'classification_error':'unsupported_generated_copy_artifact','translation_checkpoint':cp,
              'topics':[],'relevance':'not_related','viewpoints':[],
              'ai_announcement':{'status':'unverified','reason':'source_revision_pending'}}
        review['checkpoint_before_sha256']=repairer.digest(cp)
        review['source_evidence_fingerprint']=source_evidence_fingerprint(item)
        return item,review

    def test_exact_repair_adds_only_reviewed_chunk_and_preserves_every_previous_pin(self):
        item,review=self.fixture();old=copy.deepcopy(item)
        self.assertEqual(repairer.stage_reviewed_chunks({item['id']:item},[review]),[item['id']])
        self.assertEqual(item['classification_status'],'pending_classification')
        self.assertEqual(item['classification_error'],old['classification_error'])
        self.assertEqual(item['text'],review['native_source']);self.assertFalse(item['translation_complete'])
        for key,value in old['translation_checkpoint'].items():self.assertEqual(item['translation_checkpoint'][key],value)
        self.assertEqual(item['translation_checkpoint'][review['checkpoint_key']],review['reviewed_translation'])
        for field in ('topics','relevance','viewpoints','ai_announcement'):self.assertEqual(item[field],old[field])
        self.assertEqual(item['translation_checkpoint']['source_bound_chunk_repair_previous']['original_checkpoint'],old['translation_checkpoint'])

    def test_never_requeues_same_repair_after_success_or_another_failure(self):
        item,review=self.fixture();repairer.stage_reviewed_chunks({item['id']:item},[review])
        for status in ('needs_review','provisional','pending_classification'):
            item['classification_status']=status;item['classification_error']='A later held failure'
            before=copy.deepcopy(item)
            self.assertEqual(repairer.stage_reviewed_chunks({item['id']:item},[review]),[])
            self.assertEqual(item,before)

    def test_changed_source_checkpoints_error_and_protected_reviews_remain_held(self):
        for key,value in [('url','https://example.invalid'),('source_text_sha256','0'*64),
                          ('title','Changed source'),('source_text_chars',1),('source_revision_pending',False),
                          ('human_reviewed',True),('source_reviewed',True),
                          ('classification_error','http_400_invalid_prompt'),
                          ('classification_diagnostics',{'policy_denial':True}),
                          ('model_recovery_version','previous-held-input'),
                          ('classification_failure_history',[{'error':'refusal'}]),
                          ('withhold_reason','Pinned hold'),('english_translation','A different input'),
                          ('text','Different native source'),
                          ('translation_checkpoint',{}),('source_documents',[]),
                          ('ai_announcement_attempt',{'status':'failed','source':'Pinned source'})]:
            item,review=self.fixture();item[key]=value;before=copy.deepcopy(item)
            with self.subTest(key=key),self.assertRaises(RuntimeError):repairer.stage_reviewed_chunks({item['id']:item},[review])
            self.assertEqual(item,before)
        item,review=self.fixture()
        with patch.dict(os.environ,GOVERNMENT_MODEL='different-model'),self.assertRaises(RuntimeError):
            repairer.stage_reviewed_chunks({item['id']:item},[review])

    def test_changed_reviewed_chunk_or_native_plan_cannot_be_applied(self):
        for change in [('chunk_source_sha256','0'*64),('checkpoint_key','0'*64),
                       ('native_source','Other source'),('review_origin','unreviewed')]:
            item,review=self.fixture();review[change[0]]=change[1];before=copy.deepcopy(item)
            with self.subTest(field=change[0]),self.assertRaises(RuntimeError):repairer.stage_reviewed_chunks({item['id']:item},[review])
            self.assertEqual(item,before)

    def test_continuation_calls_only_the_four_never_attempted_chunks_and_summary(self):
        item,review=self.fixture();old=copy.deepcopy(item)
        repairer.stage_reviewed_chunks({item['id']:item},[review]);calls=[]
        def provider(source,classification,**kwargs):
            calls.append((source,kwargs))
            if kwargs.get('summary_only'):return {'short_english_summary':'Complete source summary.'}
            return {'english_translation':'Later translated section.','short_english_summary':'Later summary.'}
        with patch.object(collector,'ask_openai',side_effect=provider):
            translated,summary=collector.translate_document(item['text'],item['translation_checkpoint'])
        chunks=collector.translation_chunks(review['native_source'],sentence_boundaries=True)
        self.assertEqual([x[0] for x in calls if not x[1].get('summary_only')],chunks[4:])
        self.assertIn(review['reviewed_translation']['english_translation'],translated)
        for value in old['translation_checkpoint'].values():
            if 'english_translation' in value:self.assertIn(value['english_translation'],translated)
        item['english_translation']=translated;collector.finish_translation_checkpoint(item)
        saved=item['translation_checkpoint']
        self.assertEqual(saved['source_bound_chunk_repair_previous']['original_checkpoint'],old['translation_checkpoint'])
        self.assertEqual(saved['completed_review_translation']['english_translation'],translated)
        self.assertEqual(saved['completed_review_translation']['source_text'],review['native_source'])


class ReviewedRejectedTranslationTests(unittest.TestCase):
    def fixture(self):
        source=('Croatia launched civil protection training and equipment with European funding. '
                'The minister described crisis response preparations and an investigation. ')*5
        source=source.strip()
        translation=source
        summary='Croatia funded civil protection training and equipment to strengthen crisis response.'
        source_sha=hashlib.sha256(source.encode()).hexdigest()
        rejected={'english_translation':translation,
                  'short_english_summary':'Croatia funded protection,预计inMaynextyear.'}
        diagnostics={'stage':'translation','source_sha256':source_sha,'source_text':source,
                     'request_sha256':'a'*64,'response_id':'resp_test',
                     'rejected_output':rejected}
        item={'id':'reviewed-croatia','country_code':'HR','url':'https://vlada.gov.hr/reviewed/1',
              'title':'Civil protection investment','published_at':'2026-12-07T23:00:00+00:00',
              'text':source,'classification_status':'needs_review',
              'classification_error':'unsupported_generated_copy_artifact',
              'classification_diagnostics':diagnostics,'translation_checkpoint':{}}
        chunk=collector.translation_chunks(source,sentence_boundaries=True)[0]
        review={'id':item['id'],'review_origin':'source_reviewed_agent',
                'source_url':item['url'],'source_title':item['title'],
                'source_evidence_fingerprint':source_evidence_fingerprint(item),
                'source_text_sha256':source_sha,'source_text_chars':len(source),
                'reviewed_native_source':source,
                'classification_error':item['classification_error'],
                'diagnostics_sha256':repairer.digest(diagnostics),
                'rejected_output_sha256':repairer.digest(rejected),
                'request_sha256':diagnostics['request_sha256'],
                'response_id':diagnostics['response_id'],
                'checkpoint_before_sha256':repairer.digest({}),
                'model':'gpt-6-luna',
                'checkpoint_key':hashlib.sha256(('gpt-6-luna\ntranslation-v2\n'+chunk).encode()).hexdigest(),
                'reviewed_translation':translation,'reviewed_summary':summary}
        return item,review

    def test_exact_review_reuses_translation_without_replaying_rejected_request(self):
        item,review=self.fixture();original=copy.deepcopy(item)
        self.assertEqual(repairer.stage_reviewed_rejected_translations(
            {item['id']:item},[review]),[item['id']])
        self.assertEqual(item['classification_status'],'pending_classification')
        self.assertEqual(item['classification_diagnostics'],original['classification_diagnostics'])
        with patch.object(collector,'ask_openai',side_effect=AssertionError('model replay')):
            translation,summary=collector.translate_document(
                item['text'],item['translation_checkpoint'])
        self.assertEqual((translation,summary),
                         (review['reviewed_translation'],review['reviewed_summary']))
        item.update(english_translation=translation,english_summary=summary)
        collector.finish_translation_checkpoint(item)
        self.assertEqual(item['translation_checkpoint']
            ['source_bound_rejected_translation_previous']['original_diagnostics'],
            original['classification_diagnostics'])
        self.assertEqual(item['translation_checkpoint']
            ['completed_review_translation']['english_translation'],translation)
        self.assertEqual(repairer.stage_reviewed_rejected_translations(
            {item['id']:item},[review]),[])

    def test_changed_source_rejection_or_signed_record_remains_held(self):
        for field,value in [('text','Changed official source. '*20),
                            ('classification_diagnostics',{'stage':'translation','policy_denial':True}),
                            ('human_reviewed',True),('source_reviewed',True),
                            ('classification_error','http_400_invalid_prompt'),
                            ('translation_checkpoint',{'other_pin':True})]:
            item,review=self.fixture();item[field]=value;before=copy.deepcopy(item)
            with self.subTest(field=field):
                self.assertEqual(repairer.stage_reviewed_rejected_translations(
                    {item['id']:item},[review]),[])
                self.assertEqual(item,before)

    def test_reviewed_real_source_and_copy_are_pinned_to_exact_hashes(self):
        reviews=json.loads((ROOT/'data/government_rejected_translation_reviews.json').read_text())
        review=reviews[0]
        self.assertEqual(review['id'],'839aea07a814de0f262e')
        self.assertEqual(hashlib.sha256(review['reviewed_native_source'].encode()).hexdigest(),
                         review['source_text_sha256'])
        self.assertEqual(len(review['reviewed_native_source']),review['source_text_chars'])
        self.assertEqual(len(review['reviewed_summary'].split()),40)
        self.assertFalse(collector.unsupported_copy_artifacts(
            review['reviewed_native_source'],
            {'english_translation':review['reviewed_translation'],
             'short_english_summary':review['reviewed_summary']}))
        second=reviews[1]
        self.assertEqual(second['id'],'013eab324bff6453b55f')
        chunks=collector.translation_chunks(second['reviewed_native_source'],sentence_boundaries=True)
        self.assertEqual(len(chunks),2)
        self.assertEqual(chunks[0],second['reviewed_native_chunk'])
        self.assertEqual(hashlib.sha256(chunks[0].encode()).hexdigest(),second['source_chunk_sha256'])
        self.assertEqual(hashlib.sha256(second['reviewed_native_source'].encode()).hexdigest(),second['source_text_sha256'])
        self.assertLessEqual(len(second['reviewed_summary'].split()),45)
        self.assertFalse(collector.unsupported_copy_artifacts(
            chunks[0],{'english_translation':second['reviewed_translation'],
                       'short_english_summary':second['reviewed_summary']}))

    def test_exact_rejected_first_chunk_is_reused_and_only_new_chunk_is_requested(self):
        source=('Croatia met the OECD criteria. The government discussed the EU border. '*100).strip()
        chunks=collector.translation_chunks(source,sentence_boundaries=True)
        self.assertEqual(len(chunks),2)
        source_sha=hashlib.sha256(source.encode()).hexdigest()
        first_sha=hashlib.sha256(chunks[0].encode()).hexdigest()
        rejected={'english_translation':chunks[0],
                  'short_english_summary':'Croatia met the criteria [sic]'}
        diagnostics={'stage':'translation','source_sha256':first_sha,
                     'source_text':chunks[0], 'request_sha256':'b'*64,
                     'response_id':'resp_first_chunk','rejected_output':rejected}
        cp={'translation-plan-sentence-v1:'+source_sha:{'boundary_policy':'sentence-v1'}}
        item={'id':'croatia-two-chunks','country_code':'HR','url':'https://vlada.gov.hr/reviewed/2',
              'title':'OECD statement','text':source,'classification_status':'needs_review',
              'classification_error':'unsupported_generated_copy_artifact',
              'classification_diagnostics':diagnostics,'translation_checkpoint':cp}
        review={'id':item['id'],'review_origin':'source_reviewed_agent',
                'source_url':item['url'],'source_title':item['title'],
                'source_evidence_fingerprint':source_evidence_fingerprint(item),
                'source_text_sha256':source_sha,'source_text_chars':len(source),
                'reviewed_native_source':source,'source_chunk_sha256':first_sha,
                'source_chunk_chars':len(chunks[0]),'reviewed_native_chunk':chunks[0],
                'classification_error':item['classification_error'],
                'diagnostics_sha256':repairer.digest(diagnostics),
                'rejected_output_sha256':repairer.digest(rejected),
                'request_sha256':diagnostics['request_sha256'],
                'response_id':diagnostics['response_id'],
                'checkpoint_before_sha256':repairer.digest(cp),'model':'gpt-6-luna',
                'checkpoint_key':hashlib.sha256(('gpt-6-luna\ntranslation-v2\n'+chunks[0]).encode()).hexdigest(),
                'reviewed_translation':chunks[0],
                'reviewed_summary':'Croatia met the OECD criteria and discussed the EU border.'}
        original=copy.deepcopy(item)
        self.assertEqual(repairer.stage_reviewed_rejected_translations(
            {item['id']:item},[review]),[item['id']])
        calls=[]
        def provider(chunk,classification,**kwargs):
            calls.append((chunk,kwargs))
            if kwargs.get('summary_only'):
                return {'short_english_summary':'Croatia discussed OECD criteria and the EU border.'}
            return {'english_translation':chunk,
                    'short_english_summary':'The government discussed the EU border.'}
        with patch.object(collector,'ask_openai',side_effect=provider):
            translated,summary=collector.translate_document(source,item['translation_checkpoint'])
        self.assertEqual([x[0] for x in calls if not x[1].get('summary_only')],chunks[1:])
        self.assertIn(chunks[0],translated)
        self.assertEqual(item['classification_diagnostics'],original['classification_diagnostics'])
        self.assertEqual(item['translation_checkpoint']
                         ['source_bound_rejected_translation_previous']['original_checkpoint'],cp)
        self.assertTrue(summary)


if __name__=='__main__':unittest.main()


class ReviewedJoinTests(unittest.TestCase):
    def test_unicode_plan_is_pinned_and_preserves_every_word(self):
        source=('Ғылыми жобалар мақұлданды. '*170)+('Ол үшін нақты ажырату қажет '*150)
        cp={}
        with patch.object(collector,'ask_openai',side_effect=collector.ModelRateLimit('stop')) as model:
            for _ in range(2):
                with self.assertRaises(collector.ModelRateLimit):
                    collector.translate_document(source,cp)
            self.assertEqual(model.call_args_list[0],model.call_args_list[1])
            self.assertTrue(model.call_args.args[0].endswith('мақұлданды.'))
        self.assertTrue(any(k.startswith('translation-plan-unicode-v2:') for k in cp))
        self.assertEqual(' '.join(source.split()),' '.join(' '.join(collector.translation_chunks(
            source,sentence_boundaries=True,unicode_starts=True)).split()))

    def test_exact_join_and_summary_reuse_without_model(self):
        source=('Ғылыми жобалар мақұлданды. '*170)+('Ол үшін нақты ажырату қажет '*150)
        chunks=collector.translation_chunks(source)
        model='gpt-6-luna'
        cp={hashlib.sha256((model+'\ntranslation-v2\n'+c).encode()).hexdigest():
            dict(english_translation=t,short_english_summary='Research plans.')
            for c,t in zip(chunks,['Research plans. Responsibilities must be clearly…',
                                   'Ensure separation. The commission met today.'])}
        item=dict(id='example',url='https://example.org/',text=source,translation_checkpoint=cp,
                  classification_status='needs_review',classification_error='combined_translation_contains_invented_truncation_notice')
        review=dict(id='example',source_url=item['url'],review_origin='source_reviewed_agent',
            model=model,source_sha256=hashlib.sha256(source.encode()).hexdigest(),
            source_evidence_fingerprint=source_evidence_fingerprint(item),checkpoint_sha256=repairer.digest(cp),
            left_tail='Responsibilities must be clearly…',right_start='Ensure separation.',
            replacement='Responsibilities must be clearly separated.',summary='The commission met today.',
            review_kind='split_sentence')
        for change in (dict(human_reviewed=True),dict(text=source+'!'),dict(translation_checkpoint={}),
                       dict(source_reviewed=True),dict(classification_status='provisional')):
            self.assertFalse(repairer.stage_reviewed_join(dict(item,**change),review))
        with patch.object(collector,'ask_openai',side_effect=AssertionError):
            self.assertTrue(repairer.stage_reviewed_join(item,review))
            self.assertFalse(repairer.stage_reviewed_join(item,review))
            fixed=item['translation_checkpoint']
            self.assertEqual(fixed['source_bound_rejected_translation_previous']['original_checkpoint'],cp)
            t,m=collector.translate_document(source,fixed)
            self.assertEqual(m,review['summary'])
            self.assertIn(review['replacement'],t)
            self.assertNotIn('…',t)
