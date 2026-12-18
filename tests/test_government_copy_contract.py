"""Exercise the reported count, translation and held-review failure paths."""
import copy
import contextlib
import hashlib
import io
import os
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_government_news as c
import audit_government_sources as audit
from government_copy_contract import (COPY_FACT_GUIDANCE, copy_fact_issues, enumeration_facts,
                                      invented_translation_notice, unsupported_copy_artifacts, foreign_minister_count_issues)
from government_reviews import apply_confirmed_corrections

SOURCE = ('The president has appointed the following ambassadors. '
          'Xu Wei was appointed ambassador to Afghanistan, replacing Zhao Xing. '
          'Liu Jun was appointed ambassador to Bahrain, replacing Ni Ruchi.')

class CopyContractTests(unittest.TestCase):
    def test_swiss_cacheless_reader_uses_the_same_complete_archive_body(self):
        body='Full separately stored lead. Complete substantive body.'
        item=dict(country_code='CH',url='https://www.admin.ch/de/newnsb/known-id',
                  title='Exact official title',published_at='2026-11-18T16:35:59+00:00')
        entry={**item,'text':body}
        before=copy.deepcopy(item)
        with patch.object(c,'discover_switzerland',return_value=([entry],'archive')) as lookup,patch.object(c,'fetch') as generic:
            self.assertEqual(c.article_text(item),body)
        generic.assert_not_called();lookup.assert_called_once();self.assertEqual(item,before)
        cached={**item,'text':body,'source_extraction_version':'swiss-official-api-v2',
                'source_text_sha256':hashlib.sha256(body.encode()).hexdigest()}
        with patch.object(c,'discover_switzerland') as lookup:
            self.assertEqual(c.article_text(cached),body)
        lookup.assert_not_called()
        for entries in [[],[{**entry,'title':'Different article'}]]:
            with patch.object(c,'discover_switzerland',return_value=(entries,'archive')):
                with self.assertRaisesRegex(RuntimeError,'source identity changed'):
                    c.article_text(item)

    def test_war_affected_rationale_does_not_identify_a_hostile_action_target(self):
        role=dict(entity='Qatar',entity_code='QAT',role='under_pressure',
                  rationale='Qatar is explicitly described as affected by the war with Iran.')
        self.assertTrue(c.role_rationale_conflicts({'roles':[role]}))
        for reason in ['Qatar is described as targeted by missile attacks.',
                       'Qatar is explicitly described as affected by the war with Iran and targeted by attacks.',
                       'Qatar faces threats to its territory.']:
            self.assertFalse(c.role_rationale_conflicts({'roles':[{**role,'rationale':reason}]}))
        from test_government_topic_contract import TopicContractTests
        fixture=TopicContractTests();answer=fixture.classification_answer();answer['evidence_status']='reported'
        answer['roles']=[{**role,'evidence_quote':'p1'}]
        with patch.dict(c.os.environ,OPENAI_API_KEY='test'),fixture.call_classifier(answer) as request:
            with self.assertRaisesRegex(c.TopicCoverageError,'role_rationale_contradicts_assigned_role'):
                c.ask_openai('The war affects water supplies, and policy addresses AI misuse.')
        self.assertEqual(request.call_count,1)

    def test_bare_judgment_compliance_is_not_a_state_victim_role(self):
        role=dict(entity='Myanmar',entity_code='MMR',role='under_pressure',
                  rationale='Myanmar is portrayed as legally bound by the Court’s judgment and called on to comply.')
        self.assertTrue(c.role_rationale_conflicts({'roles':[role]}))
        for reason in ['Myanmar is portrayed as facing sanctions for non-compliance.',
                       'Myanmar is portrayed as legally bound by the Court’s judgment and called on to comply, while facing sanctions.',
                       'Myanmar faces asset seizure and threats of force.']:
            self.assertFalse(c.role_rationale_conflicts({'roles':[{**role,'rationale':reason}]}))
        from test_government_topic_contract import TopicContractTests
        fixture=TopicContractTests();answer=fixture.classification_answer();answer['evidence_status']='reported'
        answer['roles']=[{**role,'evidence_quote':'p1'}]
        with patch.dict(c.os.environ,OPENAI_API_KEY='test'),fixture.call_classifier(answer) as request:
            with self.assertRaisesRegex(c.TopicCoverageError,'role_rationale_contradicts_assigned_role'):
                c.ask_openai('The Court rules on water protection, and policy addresses AI misuse.')
        self.assertEqual(request.call_count,1)
        payload=json.loads(request.call_args.args[0].data)
        self.assertIn('bare legal obligation',payload['input'][0]['content'])

    def test_italian_unchanged_complete_article_repairs_the_publication_instant(self):
        old=dict(id='old',country_code='IT',url='https://www.governo.it/it/articolo/test/123',
                 published_at='2026-11-26T23:00:00+00:00',published_date='2026-11-27',
                 publication_precision='instant',source_text_sha256='same',
                 english_summary='Approved copy',classification_status='provisional')
        fresh={**old,'published_at':'2026-11-27T18:34:43+00:00',
               'source_extraction_version':c.ITALY_TEXT_POLICY,'text':'Complete source body.'}
        item=copy.deepcopy(old);c.update_discovered_date(item,fresh)
        self.assertEqual(item['published_at'],fresh['published_at'])
        self.assertEqual(item['english_summary'],old['english_summary'])
        self.assertEqual(item['classification_status'],'provisional')
        for change in [{'human_reviewed':True},{'source_reviewed':True},
                       {'source_text_sha256':'changed'}]:
            item={**old,**change};before=copy.deepcopy(item)
            c.update_discovered_date(item,fresh)
            self.assertEqual(item,before)
        item=copy.deepcopy(old);c.update_discovered_date(item,{**fresh,'source_extraction_version':'old-prefix-reader'})
        self.assertEqual(item['published_at'],old['published_at'])

    def test_active_threat_rationale_cannot_support_a_passive_victim_role(self):
        role=dict(entity='Iran',entity_code='IRN',role='under_pressure',
                  rationale='Iran is explicitly portrayed as threatening the Strait of Hormuz.')
        self.assertTrue(c.role_rationale_conflicts({'roles':[role]}))
        self.assertFalse(c.role_rationale_conflicts({'roles':[{**role,'role':'projecting_power'}]}))
        for reason in ['Iran is portrayed as facing sanctions and military attacks.',
                       'Iran is explicitly portrayed as threatening shipping while facing sanctions.',
                       'Iran condemns threats against its territory.']:
            self.assertFalse(c.role_rationale_conflicts({'roles':[{**role,'rationale':reason}]}))
        from test_government_topic_contract import TopicContractTests
        fixture=TopicContractTests();answer=fixture.classification_answer();answer['evidence_status']='reported'
        answer['roles']=[{**role,'evidence_quote':'p1'}]
        with patch.dict(c.os.environ,OPENAI_API_KEY='test'),fixture.call_classifier(answer) as request:
            with self.assertRaisesRegex(c.TopicCoverageError,'role_rationale_contradicts_assigned_role'):
                c.ask_openai('Iran threatens water security, and policy addresses AI misuse.')
        self.assertEqual(request.call_count,1)
        self.assertIn('attacked, coerced or threatened',c.topic_repair_feedback('role_rationale_contradicts_assigned_role'))

    def test_canadian_fresh_and_cached_readers_share_bilingual_footer_boundaries(self):
        url='https://www.canada.ca/fr/affaires-mondiales/nouvelles/2026/11/test.html'
        body='Official title. '+('Complete substantive proposition. '*5)+'The actual final proposition.'
        for heading in ['Contacts','Personnes-ressources']:
            markup=('<meta name="dcterms.issued" content="2026-11-11">'
                    '<div class="news-release-container"><p>'+body+'</p><h2>'+heading+
                    '</h2><p>Media contacts and keyword footer.</p></div>').encode()
            with patch.object(c,'fetch',return_value=(None,markup)):
                info=c.canada_news_metadata(url);fresh=c.article_text({'country_code':'CA','url':url})
            self.assertEqual(fresh,info['text']);self.assertEqual(fresh,body)
            item={'country_code':'CA','url':url,'source_extraction_version':c.CANADA_TEXT_POLICY,
                  'text':info['text'],'source_text_sha256':hashlib.sha256(info['text'].encode()).hexdigest()}
            with patch.object(c,'fetch') as network:
                self.assertEqual(c.article_text(item),fresh)
            network.assert_not_called()

    def test_complete_foreign_minister_signatory_list_is_counted_without_guessing(self):
        corrections=json.loads((Path(__file__).resolve().parents[1]/'data/government_corrections.json').read_text())
        fixed=next(x for x in corrections if x['id']=='4ae29c7771c120159173')
        source=fixed['translation_evidence']['english_translation']
        issue=foreign_minister_count_issues(source,{'english_summary':'Foreign ministers from 30 countries condemn the attacks.'})
        self.assertEqual(len(issue),1);self.assertIn('29 countries',issue[0]['explanation'])
        self.assertEqual(copy_fact_issues(source,{'english_summary':fixed['english_summary']}),[])
        self.assertTrue(copy_fact_issues(source,{'ticker_message':'Ministers from 30 countries condemn attacks.'}))
        self.assertEqual(copy_fact_issues(source,{'english_summary':'Ministers from 30 countries meet separately on trade.'}),[])
        for ambiguous in ['The Foreign Ministers of Canada, Australia and Trinidad and Tobago condemn the attacks.',
                          'The Foreign Ministers of Canada and the European Union condemn the attacks.']:
            self.assertEqual(foreign_minister_count_issues(ambiguous,{'english_summary':'Ministers from 30 countries condemn attacks.'}),[])
        self.assertEqual(foreign_minister_count_issues('The Foreign Ministers of Canada and Australia condemn attacks.',
                         {'english_summary':'Ministers from 2 countries condemn attacks; 30 projects continue.'}),[])

    def test_scoped_historical_role_repairs_keep_source_quotes_and_human_protection(self):
        corrections=json.loads((Path(__file__).resolve().parents[1]/'data/government_corrections.json').read_text())
        ids=['4283e42169ab35e06d70','70cb396453d05324cbbd','aaeb67e10ba010163335',
             'e5fa7a4dc7d50ff79164','080a7894bf76af05fa49','4ae29c7771c120159173',
             'ef6a3ec8ed059fad3f1d','de8ec3d0324192011e4c']
        for ident in ids:
            fix=next(x for x in corrections if x['id']==ident)
            self.assertTrue(c.source_contains_quotes(fix['translation_evidence']['english_translation'],fix))
            self.assertTrue(c.role_country_codes_match(fix))
            original={'id':ident,'human_reviewed':True};signed=copy.deepcopy(original)
            self.assertEqual(apply_confirmed_corrections([signed],[fix]),([],[ident]));self.assertEqual(original,signed)
            self.assertEqual(copy_fact_issues(fix['translation_evidence']['english_translation'],
                             {k:v for k,v in fix.items() if k in ['english_summary','ticker_message']}),[])
        by={x['id']:x for x in corrections}
        self.assertEqual(by[ids[0]]['roles'],[]);self.assertNotIn('migration_displacement',by[ids[0]]['topics'])
        self.assertEqual(by[ids[2]]['roles'],[])
        self.assertNotIn('Thomas Massie',[x['speaker'] for x in by[ids[-1]]['viewpoints']])
        self.assertIn('technology_supply_chains',by[ids[-1]]['topics'])

    def test_global_role_country_catalog_does_not_expand_collection(self):
        self.assertEqual(len(c.ROLE_COUNTRY_CATALOG['countries']),248)
        for country in c.ROLE_COUNTRY_CATALOG['countries']:
            self.assertRegex(country['iso3'],r'^[A-Z]{3}$')
            self.assertIn(country['iso3'],c.ROLE_ENTITY_CODES)
        for entity,code,wrong in [('Rwanda','RWA','RUS'),
                                 ('Rwanda Defence Forces','RWA','RUS'),
                                 ('Rwanda Defense Forces','RWA','RUS'),
                                 ('Rwandan Defence Forces','RWA','RUS'),
                                 ('Rwandan Defense Forces','RWA','RUS'),
                                 ('Government of Rwanda','RWA','RUS'),
                                 ('Democratic Republic of the Congo','COD','OTHER'),
                                 ('Republic of the Congo','COG','COD'),
                                 ('Australia','AUS','AUT'),('Mexico','MEX','MDA'),
                                 ('Cuba','CUB','CZE'),('Mauritius','MUS','MCO')]:
            with self.subTest(entity=entity):
                self.assertTrue(c.role_country_codes_match({'roles':[dict(entity=entity,entity_code=code)]}))
                self.assertFalse(c.role_country_codes_match({'roles':[dict(entity=entity,entity_code=wrong)]}))
        self.assertTrue(c.role_country_codes_match({'roles':[dict(entity='Congo',entity_code='COD')]}))
        self.assertTrue(c.role_country_codes_match({'roles':[dict(entity='International Contact Group',entity_code='OTHER')]}))
        self.assertTrue(c.role_country_codes_match({'roles':[dict(entity='Front pour la refondation de la nation',entity_code='OTHER')]}))
        self.assertNotIn('RW',c.COLLECTOR_READY_CODES)
        self.assertNotIn('CD',c.COLLECTOR_READY_CODES)

    def test_global_actor_schema_holds_the_observed_Rwanda_mismatch_without_replay(self):
        from test_government_topic_contract import TopicContractTests
        fixture=TopicContractTests();answer=fixture.classification_answer()
        answer['evidence_status']='reported'
        answer['roles']=[dict(entity='Rwanda',entity_code='RUS',role='projecting_power',
                              evidence_quote='p1',rationale='Rwandan forces threaten essential supplies.')]
        source='Rwanda’s attacks threaten water supply security, and policy addresses AI misuse.'
        with patch.dict(c.os.environ,OPENAI_API_KEY='test'),fixture.call_classifier(answer) as request:
            with self.assertRaisesRegex(c.TopicCoverageError,'role_country_code_mismatch'):
                c.ask_openai(source)
        self.assertEqual(request.call_count,1)
        answer['roles'][0]['entity_code']='RWA'
        with patch.dict(c.os.environ,OPENAI_API_KEY='test'),fixture.call_classifier(answer) as request:
            result=c.ask_openai(source)
        self.assertEqual(result['roles'][0]['entity_code'],'RWA')
        payload=json.loads(request.call_args.args[0].data)
        codes=payload['text']['format']['schema']['properties']['roles']['items']['properties']['entity_code']['enum']
        self.assertIn('RWA',codes);self.assertIn('COD',codes)
        self.assertIn('not non-compliance or harm to civilians',payload['input'][0]['content'])

    def test_belgian_repairs_are_bound_to_source_and_preserve_signed_decisions(self):
        corrections=json.loads((Path(__file__).resolve().parents[1]/'data/government_corrections.json').read_text())
        for ident in ['feb3b1a87806e79079bd','67d544a9c13e558995c6']:
            fix=next(x for x in corrections if x['id']==ident)
            signed={'id':ident,'human_reviewed':True,'roles':[]}
            original=copy.deepcopy(signed)
            self.assertEqual(apply_confirmed_corrections([signed],[fix]),([],[ident]))
            self.assertEqual(signed,original)
            changed={'id':ident,'url':'https://example.org/a-different-source'}
            original=copy.deepcopy(changed)
            self.assertEqual(apply_confirmed_corrections([changed],[fix]),([],[ident]))
            self.assertEqual(changed,original)

    def test_retained_fragment_join_is_held_before_summary_or_classifier_replay(self):
        source='Complete official sentence. '*270
        chunks=c.translation_chunks(source)
        self.assertEqual(len(chunks),2)
        for fragments in [('They sustain …','…cultural life.'),
                          ('Our foreign…','Politics must be principled.')]:
            cache={hashlib.sha256((os.getenv('GOVERNMENT_MODEL','gpt-6-luna')+'\ntranslation-v2\n'+chunk).encode()).hexdigest():
                   {'english_translation':fragment,'short_english_summary':'A complete passage.'}
                   for chunk,fragment in zip(chunks,fragments)}
            original=copy.deepcopy(cache)
            with patch.object(c,'ask_openai') as model,self.assertRaisesRegex(
                    c.ModelOutputError,'combined_translation_contains'):
                c.translate_document(source,cache)
            model.assert_not_called();self.assertEqual(cache,original)

    def test_chunk_seam_guard_preserves_actual_source_ellipses(self):
        self.assertTrue(invented_translation_notice('Complete original without omissions.',
                                                   'Our foreign…\nPolitics must be principled.'))
        self.assertFalse(invented_translation_notice('The speaker paused… then continued.',
                                                    'The speaker paused…\nthen continued.'))
        self.assertFalse(invented_translation_notice('A complete original.',
                                                    'He described a pause… and continued.'))

    def test_fresh_translation_keeps_former_minister_name_in_one_source_chunk(self):
        phrase='former Minister Romain Schneider'
        source=('Complete sentence. '*400)[:5966]+'The film features '+phrase+'. Issued by ADEM.'
        # A legacy word-only partition cuts this actual office/name pattern.
        self.assertFalse(any(phrase in x for x in c.translation_chunks(source)))
        chunks=c.translation_chunks(source,sentence_boundaries=True)
        self.assertTrue(any(phrase in x for x in chunks))
        self.assertEqual(''.join(chunks).replace(' ',''),source.replace(' ',''))

    def test_collector_classifies_the_literal_English_body_without_translation_calls(self):
        source=('The department announces a routine public meeting. '*145)+'The actual final sentence.'
        labels={'relevance':'not_related','topics':[],'roles':[],'viewpoints':[],
                'evidence_status':'reported','evidence_quote':'','confidence':0.99,
                'viewpoint_structure':'single_viewpoint','short_rationale':'Routine meeting logistics.',
                'ticker_message':'The department announces a routine public meeting.'}
        review={**labels,'topic_checks':dict.fromkeys(c.TOPICS,'')}
        def model(text,classification=True,*args,**kwargs):
            self.assertEqual(text,source)
            if kwargs.get('summary_only'):
                return {'short_english_summary':'The department announces a routine public meeting.'}
            return labels if classification else review
        record={'id':'1234567890abcdef1234','country':'Canada','country_code':'CA','source_language':'en',
                'url':'https://www.canada.ca/en/department-finance/news/2026/12/test.html',
                'title':'Routine meeting','published_at':'2026-12-01T05:00:00+00:00',
                'classification_status':'pending_classification'}
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);state=root/'state.json';public=root/'government-data.json'
            state.write_text(json.dumps({'items':[record],'calibration_complete':True}))
            with patch.multiple(c,STATE=state,PUBLIC=public,CORRECTIONS=root/'none.json',
                                SUMMARY_OVERRIDES=root/'overrides.json',REVIEW_QUEUE=root/'review.json'),patch.object(
                    sys,'argv',['collector','--classify-only']),patch.object(c,'article_text',return_value=source),patch.object(
                    c,'translate_document',side_effect=AssertionError('English original was translated')),patch.object(
                    c,'ask_openai',side_effect=model) as requests,contextlib.redirect_stdout(io.StringIO()):
                c.main()
            item=json.loads(public.read_text())['items'][0]
            self.assertEqual(item['classification_status'],'provisional')
            self.assertEqual(item['source_text_chars'],len(source))
            self.assertEqual(item['translated_text_chars'],len(source))
            self.assertEqual(requests.call_count,3)
            self.assertEqual(sum(bool(x.kwargs.get('summary_only')) for x in requests.call_args_list),1)

    def test_verified_English_original_uses_one_summary_request_and_reuses_it(self):
        source='First complete official proposition. '*190+'The actual final proposition.'
        checkpoint={};progress=[]
        with patch.object(c,'ask_openai',return_value={'short_english_summary':'The government announces a new financial stability dialogue.'}) as model:
            summary=c.summarize_publisher_english(source,checkpoint,lambda:progress.append(copy.deepcopy(checkpoint)))
            self.assertEqual(c.summarize_publisher_english(source,checkpoint),summary)
        model.assert_called_once_with(source,False,summary_only=True,english_source_summary=True)
        self.assertTrue(next(iter(progress[0].values()))['pending'])
        self.assertFalse(any(v.get('pending') for v in checkpoint.values()))
        self.assertEqual(source,'First complete official proposition. '*190+'The actual final proposition.')

    def test_uncertain_English_summary_is_held_even_if_the_model_setting_changes(self):
        source='Complete official English original.';checkpoint={}
        with patch.object(c,'ask_openai',side_effect=c.ModelRateLimit('rate limit')):
            with self.assertRaises(c.ModelRateLimit):c.summarize_publisher_english(source,checkpoint)
        retained=copy.deepcopy(checkpoint)
        with patch.dict(os.environ,GOVERNMENT_MODEL='another-model'),patch.object(c,'ask_openai') as model:
            with self.assertRaisesRegex(c.ModelOutputError,'pending_inspection'):
                c.summarize_publisher_english(source,checkpoint)
        model.assert_not_called();self.assertEqual(checkpoint,retained)

    def test_retained_English_summary_must_pass_current_source_copy_checks(self):
        source='Complete English original without broken conjunctions.'
        key=c.publisher_english_summary_key(source)
        checkpoint={key:{'short_english_summary':'Plans protect and’sovereignty.'}}
        retained=copy.deepcopy(checkpoint)
        with patch.object(c,'ask_openai') as model,self.assertRaisesRegex(c.ModelOutputError,'invalid_source_facts'):
            c.summarize_publisher_english(source,checkpoint)
        model.assert_not_called();self.assertEqual(checkpoint,retained)

    def test_English_summary_keeps_invented_notice_and_reader_bounds_held(self):
        source='Complete original with a real continuation.'
        for summary in ('The supplied text ends mid-sentence.', 'word '*46):
            checkpoint={}
            with patch.object(c,'ask_openai',return_value={'short_english_summary':summary}) as model:
                with self.assertRaises(c.ModelOutputError):c.summarize_publisher_english(source,checkpoint)
            model.assert_called_once_with(source,False,summary_only=True,english_source_summary=True)
            self.assertTrue(next(iter(checkpoint.values()))['pending'])
        with patch.object(c,'ask_openai') as model:
            with self.assertRaisesRegex(c.ModelOutputError,'outside_bound'):
                c.summarize_publisher_english('x'*75_001,{})
        model.assert_not_called()
        marker='The supplied text ends mid-sentence.'
        self.assertFalse(invented_translation_notice('The original author wrote: '+marker,marker))

    def test_publisher_summary_request_identifies_complete_original_and_requests_no_translation(self):
        source='Complete official English original with a real ending.'
        with patch.dict(os.environ,OPENAI_API_KEY='test'),patch.object(c.urllib.request,'urlopen',side_effect=RuntimeError('capture')) as request:
            with self.assertRaises(RuntimeError):c.summarize_publisher_english(source,{})
        payload=json.loads(request.call_args.args[0].data)
        rendered=json.dumps(payload,ensure_ascii=False)
        self.assertIn('complete original official communication, already in English',rendered)
        self.assertIn('Do not translate or rewrite its body',rendered)
        self.assertEqual(payload['text']['format']['schema']['required'],['short_english_summary'])
        request.assert_called_once()

    def test_unbracketed_mid_sentence_notice_is_source_bound(self):
        marker='The source text ends mid-sentence after “the law of the …”.'
        self.assertTrue(invented_translation_notice('The complete source continues with four more laws.',marker))
        self.assertFalse(invented_translation_notice('The editor wrote: '+marker,marker))
        self.assertTrue(invented_translation_notice('Complete original.','The source ends mid sentence.'))
        self.assertFalse(invented_translation_notice('Ordinary source.','He paused mid-sentence and continued.'))

    def test_invented_notice_in_chunk_summary_is_held_without_cache_or_model_replay(self):
        source='Full original with its actual continuation and ending.'
        result={'english_translation':'Full English original with its continuation and ending.',
                'short_english_summary':'The source text ends mid-sentence.'}
        key=hashlib.sha256((os.getenv('GOVERNMENT_MODEL','gpt-6-luna')+'\ntranslation-v2\n'+source).encode()).hexdigest()
        checkpoint={key:copy.deepcopy(result)}
        with patch.object(c,'ask_openai') as model,self.assertRaisesRegex(c.ModelOutputError,'cached_translation_contains'):
            c.translate_document(source,checkpoint)
        model.assert_not_called();self.assertEqual(checkpoint[key],result)
        with patch.object(c,'ask_openai',return_value=result) as model,self.assertRaisesRegex(c.ModelOutputError,'invented_translation_truncation_notice'):
            c.translate_document(source,{})
        model.assert_called_once_with(source,False)

    def test_retained_combined_summary_notice_is_checked_against_complete_original(self):
        source='a'*6000+'b'*1409
        checkpoint={}
        for chunk,label in zip(c.translation_chunks(source),('First.','Second.')):
            key=hashlib.sha256((os.getenv('GOVERNMENT_MODEL','gpt-6-luna')+'\ntranslation-v2\n'+chunk).encode()).hexdigest()
            checkpoint[key]={'english_translation':label,'short_english_summary':label}
        summary_key=hashlib.sha256((os.getenv('GOVERNMENT_MODEL','gpt-6-luna')+'\nsummary-v1\nFirst.\nSecond.').encode()).hexdigest()
        checkpoint[summary_key]={'short_english_summary':'The source ends mid-sentence.'}
        with patch.object(c,'ask_openai') as model,self.assertRaisesRegex(c.ModelOutputError,'invented_translation_summary_truncation_notice'):
            c.translate_document(source,checkpoint)
        model.assert_not_called();self.assertIn(summary_key,checkpoint)

    def test_review_resolves_only_the_exact_pending_source_revision(self):
        correction={'id':'held','review_origin':'source_reviewed_agent',
                    'reviewed_source_sha256':'reviewed-body','source_text_sha256':'reviewed-body',
                    'resolves_source_revision_sha256':'reviewed-body',
                    'resolves_classification_error':'topic_review_invalid_rationale_or_ticker',
                    'relevance':'related','topics':['civil_protection']}
        item={'id':'held','source_text_sha256':'reviewed-body',
              'source_revision_pending':True,'source_revision_sha256':'reviewed-body',
              'classification_error':'topic_review_invalid_rationale_or_ticker'}
        reviewed=copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([reviewed],[correction]),(['held'],[]))
        self.assertNotIn('source_revision_pending',reviewed)
        self.assertNotIn('source_revision_sha256',reviewed)
        self.assertEqual(apply_confirmed_corrections([reviewed],[correction]),(['held'],[]))
        for changed in ({**item,'source_revision_sha256':'later-body'},
                        {**item,'human_reviewed':True}):
            before=copy.deepcopy(changed)
            self.assertEqual(apply_confirmed_corrections([changed],[correction]),([],['held']))
            self.assertEqual(changed,before)
        mismatch={**correction,'resolves_source_revision_sha256':'unreviewed-body'}
        self.assertEqual(apply_confirmed_corrections([copy.deepcopy(item)],[mismatch]),([],['held']))
        # A reviewed update can replace the exact old accepted body with the
        # pending new body; its old-hash guard and new revision hash are distinct.
        transition={**correction,'source_text_sha256':'new-reviewed-body',
                    'resolves_source_revision_sha256':'new-reviewed-body'}
        prior={**item,'source_revision_sha256':'new-reviewed-body'}
        self.assertEqual(apply_confirmed_corrections([prior],[transition]),(['held'],[]))
        self.assertEqual(prior['source_text_sha256'],'new-reviewed-body')
        self.assertNotIn('source_revision_pending',prior)
        newer={**item,'source_revision_sha256':'newer-unreviewed-body'}
        self.assertEqual(apply_confirmed_corrections([newer],[transition]),([],['held']))

    def test_fresh_translation_keeps_the_counted_noun_and_minister_title_in_one_chunk(self):
        prefix='Αρχή. '+('λέξη '*1174)+'Τέλος προηγούμενης πρότασης. '
        proposition=('Ο Υπουργός Προστασίας του Πολίτη είπε ότι έχουν εξαρθρωθεί '
                     'παραπάνω από 300 εγκληματικές οργανώσεις. ')
        source=prefix+proposition+('Συνέχεια. '*170)
        legacy=c.translation_chunks(source)
        fresh=c.translation_chunks(source,sentence_boundaries=True)
        self.assertNotEqual(fresh,legacy)
        self.assertTrue(any(proposition.strip() in x for x in fresh))
        self.assertEqual(' '.join(source.split()),' '.join(' '.join(fresh).split()))
        self.assertTrue(all(len(x)<=6000 for x in fresh))

    def test_new_boundary_plan_is_retained_before_failure_and_reuses_completed_translation(self):
        source=('First complete sentence. '*180)+('A long second sentence with many words '*70)+'. '+('Continuation. '*180)
        fresh=c.translation_chunks(source,sentence_boundaries=True)
        self.assertNotEqual(fresh,c.translation_chunks(source))
        checkpoint={};progress=[]
        first={'english_translation':'Translated first complete passage.','short_english_summary':'First.'}
        with patch.object(c,'ask_openai',side_effect=[first,c.ModelRateLimit('rate limit')]),self.assertRaises(c.ModelRateLimit):
            c.translate_document(source,checkpoint,lambda:progress.append(copy.deepcopy(checkpoint)))
        self.assertTrue(any(x.startswith('translation-plan-sentence-v1:') for x in checkpoint))
        self.assertTrue(progress)
        with patch.object(c,'ask_openai',side_effect=[{'english_translation':'Translated continuation.','short_english_summary':'Second.'},{'short_english_summary':'Complete summary.'}]) as model:
            translated,_=c.translate_document(source,checkpoint)
        self.assertEqual(translated,'Translated first complete passage.\nTranslated continuation.')
        self.assertEqual(model.call_args_list[0].args[0],fresh[1])
        self.assertEqual(model.call_count,2)

    def test_retained_legacy_plan_and_failed_input_are_not_repartitioned(self):
        source=('First complete sentence. '*180)+('A long second sentence with many words '*70)+'. '+('Continuation. '*180)
        legacy=c.translation_chunks(source)
        key=hashlib.sha256((os.getenv('GOVERNMENT_MODEL','gpt-6-luna')+'\ntranslation-v2\n'+legacy[0]).encode()).hexdigest()
        cached={key:{'english_translation':'Retained first passage.','short_english_summary':'First.'}}
        with patch.object(c,'ask_openai',side_effect=c.ModelRateLimit('held')) as model,self.assertRaises(c.ModelRateLimit):
            c.translate_document(source,cached)
        model.assert_called_once_with(legacy[1],False)
        self.assertEqual(set(cached),{key})
        cached[key]['english_translation']='[The supplied source ends here.]'
        with patch.object(c,'ask_openai') as model,self.assertRaisesRegex(c.ModelOutputError,'cached_translation_contains'):
            c.translate_document(source,cached)
        model.assert_not_called()

    def test_translation_prompt_preserves_units_attachment_and_cost_of_living_context(self):
        with patch.dict(os.environ,OPENAI_API_KEY='test'),patch.object(c.urllib.request,'urlopen',side_effect=RuntimeError('capture')) as request:
            with self.assertRaises(RuntimeError):c.ask_openai('Πετρέλαιο θέρμανσης 40 λεπτά. Για την ακρίβεια.',False)
        payload=json.dumps(json.loads(request.call_args.args[0].data),ensure_ascii=False)
        for phrase in ('criminal organizations dismantled are not cases','must not move to diesel support','prices means the cost of living','without inventing ellipses'):
            self.assertIn(phrase,payload)
        request.assert_called_once()

    def test_expanded_superintelligence_is_identified_without_promoting_a_sector_list(self):
        source='Phones, defensive weapons, Super Intelligence (SI), and consumer electronics rely on advanced chips.'
        with patch.dict(os.environ,OPENAI_API_KEY='test'),patch.object(c.urllib.request,'urlopen',side_effect=RuntimeError('capture')) as request:
            with self.assertRaises(RuntimeError):c.ask_openai(source)
        payload=json.dumps(json.loads(request.call_args.args[0].data),ensure_ascii=False)
        self.assertIn("the acronym's identity is established; do not call it ambiguous",payload)
        self.assertIn('does not alone establish an AI security policy or protective action',payload)
        request.assert_called_once()

    def test_supplied_source_ending_marker_variant_is_held_without_cache_replay(self):
        source='Complete official source with a real continuation and ending.'
        marker='[The supplied source ends here.]'
        self.assertTrue(invented_translation_notice(source,'First part. '+marker+' Continued part.'))
        self.assertFalse(invented_translation_notice('The author quoted '+marker,'[The supplied\nsource ends here.]'))
        key=hashlib.sha256((os.getenv('GOVERNMENT_MODEL','gpt-6-luna')+'\ntranslation-v2\n'+source).encode()).hexdigest()
        cached={key:{'english_translation':'First part. '+marker+' Continued part.', 'short_english_summary':'Summary.'}}
        with patch.object(c,'ask_openai') as model:
            with self.assertRaisesRegex(c.ModelOutputError,'cached_translation_contains'):
                c.translate_document(source,cached)
        model.assert_not_called();self.assertIn(key,cached)

    def test_complete_reappointment_list_keeps_nomination_people_and_position_units_separate(self):
        source = 'Presidential Actions Nominations Sent to the Senate Nominations & Appointments December 3, 2026 NOMINATIONS SENT TO THE SENATE: Nelwyn Inman, of Tennessee, to be a Member of the Board of Directors of the Tennessee Valley Authority for the remainder of the term expiring May 18, 2027. Nelwyn Inman, of Tennessee, to be a Member of the Board of Directors of the Tennessee Valley Authority for a term expiring May 18, 2032. (Reappointment) Timothy Smith, of Mississippi, to be a Member of the Board of Directors of the Tennessee Valley Authority for a term expiring May 18, 2031. Michael Tagert, of Mississippi, to be a Member of the Board of Directors of the Tennessee Valley Authority for a term expiring May 18, 2032. Michael Turner, of Tennessee, to be a Member of the Board of Directors of the Tennessee Valley Authority for a term expiring May 18, 2031.'
        for text in ('Five nominations for four people.',
                     'The President sent five Tennessee Valley Authority board nominations for four people.',
                     'Four people submitted five nominations.',
                     'Four nominees include one reappointment.'):
            self.assertEqual(copy_fact_issues(source,{'ticker_message':text}),[])
        for text in ('Five Tennessee Valley Authority board positions.',
                     'Five people were nominated.', 'Four board nominations were sent.'):
            self.assertTrue(copy_fact_issues(source,{'ticker_message':text}),text)
        for partial in (source+' Additional nominees will follow.',
                        source.replace('NOMINATIONS SENT TO THE SENATE:','Examples of nominees:'),
                        source.replace('of the Tennessee Valley Authority for a term expiring May 18, 2031.',
                                       'of a Different Board for a term expiring May 18, 2031.',1)):
            self.assertEqual(copy_fact_issues(partial,{'ticker_message':'Five people were nominated.'}),[])
        response={'status':'completed','output_text':json.dumps({
            'short_english_summary':'The President sent nominations for five Tennessee Valley Authority board positions.'})}
        with patch.dict(os.environ,OPENAI_API_KEY='test'), patch.object(c.urllib.request,'urlopen',
                return_value=io.BytesIO(json.dumps(response).encode())) as request:
            with self.assertRaisesRegex(c.ModelOutputError,'copy_count_contradicts_complete_source_list'):
                c.ask_openai(source,False,summary_only=True)
        self.assertEqual(request.call_count,1)

    def test_scope_and_count_examples_reach_existing_stages_without_extra_requests(self):
        for mode in ({},{'classification':False,'topic_review':True},
                     {'classification':False,'topic_candidates':{'other_security':'Legal certainty.'}},
                     {'classification':False,'summary_only':True}):
            with self.subTest(mode=mode), patch.dict(os.environ,OPENAI_API_KEY='test'), patch.object(
                    c.urllib.request,'urlopen',side_effect=RuntimeError('capture')) as request:
                with self.assertRaises(RuntimeError):c.ask_openai('Complete official source.',**mode)
            payload=json.dumps(json.loads(request.call_args.args[0].data),ensure_ascii=False)
            self.assertIn('nominations, distinct people, terms and board positions are different',payload)
            self.assertIn('criminal noncitizens unlawfully in a country who harm people',payload)
            if not mode.get('summary_only'):
                self.assertIn('food sovereignty does not establish sovereignty_borders',payload)
                self.assertIn('Legal certainty in a cadastral boundary consultation',payload)
            self.assertEqual(request.call_count,1)

    def test_four_corrections_are_bound_to_source_and_preserve_unaffected_labels_and_dates(self):
        corrections={x['id']:x for x in json.loads(
            (Path(__file__).resolve().parents[1]/'data/government_corrections.json').read_text())}
        fixtures = [{'english_summary': 'Launched on 21 October, the “Beira Atlântico” BUPi consultation lets rural and '
                             'mixed-use landowners in Ílhavo, Mira, Santa Maria da Feira and Vagos verify boundaries '
                             'and submit complaints until 18 January 2027; accepted or uncontested submissions may '
                             'enter the Cadastral Map, without establishing ownership.',
          'id': 'f72ecb57a6737a7283eb',
          'published_at': '2026-12-04T12:10:00+00:00',
          'relevance': 'related',
          'source_text_chars': 3111,
          'source_text_sha256': None,
          'title': 'Cadastro Predial. Consulta pública a decorrer para verificação dos limites dos prédios',
          'topics': ['other_security'],
          'translated_text_chars': 3140,
          'url': 'https://portugal.gov.pt/pt/gc25/comunicacao/comunicados/cadastro-predial-consulta-publica-a-decorrer-para-verificacao-dos-limites-dos-predios'},
         {'english_summary': 'On December 3, 2026, the President marked National Impaired Driving Prevention Month, '
                             'citing nearly 12,000 annual deaths and nationwide enforcement campaigns, and pledged '
                             'continued enforcement while calling for deportation of criminal offenders and support '
                             'for law enforcement.',
          'id': '3e91792bfd699e0f8c91',
          'published_at': '2026-12-03T22:45:13+00:00',
          'relevance': 'related',
          'source_text_chars': 2991,
          'source_text_sha256': None,
          'title': 'Presidential Message on National Impaired Driving Prevention Month',
          'topics': ['civil_protection', 'migration_displacement'],
          'translated_text_chars': 2991,
          'url': 'https://www.whitehouse.gov/briefings-statements/2026/12/presidential-message-on-national-impaired-driving-prevention-month-dd44/'},
         {'english_summary': 'On December 3, 2026, the President sent the Senate nominations of Nelwyn Inman, '
                             'Timothy Smith, Michael Tagert, and Michael Turner to the Tennessee Valley Authority '
                             'Board; Inman was nominated to complete a term ending May 18, 2027, and for '
                             'reappointment through May 18, 2032.',
          'id': '2722b7ca469367568d6d',
          'published_at': '2026-12-03T20:24:00+00:00',
          'relevance': 'not_related',
          'source_text_chars': 856,
          'source_text_sha256': None,
          'title': 'Nominations Sent to the Senate',
          'topics': [],
          'translated_text_chars': 856,
          'url': 'https://www.whitehouse.gov/presidential-actions/2026/12/nominations-sent-to-the-senate-d0e6/'},
         {'english_summary': 'On December 1, 2026, Minister Rebecca Chartrand announced phased Nutrition North '
                             'Canada subsidy-rate recalibration and expanded eligibility from spring 2027. Budget '
                             '2026 allocates $610.3 million over four years from 2027–28, plus $118.1 million in '
                             '2031–32 and $117 million annually thereafter.',
          'id': '25d9de679b9754145ed0',
          'published_at': '2026-12-01T05:00:00+00:00',
          'relevance': 'related',
          'source_text_chars': 12071,
          'source_text_sha256': '14156e420f16930e00ed2bfc528b25e5c291f3f70e8c46a9ac851fa1b4e53fe5',
          'title': 'Significant Nutrition North Canada Reforms Help Lower Food Costs and Strengthen Food Security in '
                   'the North',
          'topics': ['food_security',
                     'economic_financial_security',
                     'critical_infrastructure',
                     'climate_environment',
                     'sovereignty_borders'],
          'translated_text_chars': 12071,
          'url': 'https://www.canada.ca/en/crown-indigenous-relations-northern-affairs/news/2026/12/significant-nutrition-north-canada-reforms-help-lower-food-costs-and-strengthen-food-security-in-the-north.html'}]
        for original in fixtures:
            with self.subTest(id=original['id']):
                correction=corrections[original['id']];item=copy.deepcopy(original)
                self.assertEqual(apply_confirmed_corrections([item],[correction]),([item['id']],[]))
                self.assertFalse(item['human_reviewed']);self.assertEqual(item['published_at'],original['published_at'])
                self.assertEqual(item['id'],original['id']);self.assertEqual(item['url'],original['url'])
                after=copy.deepcopy(item);self.assertEqual(apply_confirmed_corrections([item],[correction]),([item['id']],[]));self.assertEqual(item,after)
                for change in ({'human_reviewed':True},{'source_text_sha256':'changed body'},{'published_at':'2027-01-01T00:00:00Z'}):
                    changed={**original,**change};before=copy.deepcopy(changed)
                    self.assertEqual(apply_confirmed_corrections([changed],[correction]),([],[item['id']]))
                    self.assertEqual(changed,before)
                if item['id']=='f72ecb57a6737a7283eb':
                    self.assertEqual(item['topics'],[]);self.assertEqual(item['relevance'],'not_related')
                elif item['id']=='25d9de679b9754145ed0':
                    self.assertEqual(item['topics'],[x for x in original['topics'] if x!='sovereignty_borders'])
                    self.assertEqual(item['english_summary'],original['english_summary'])
                else:
                    self.assertEqual(item['topics'],original['topics'])
                if item['id']=='3e91792bfd699e0f8c91':
                    self.assertIn('criminal noncitizens unlawfully in the United States who harm innocent Americans',item['english_summary'])

    def test_observed_garbled_copy_is_held_but_literal_source_remains_quotable(self):
        bad = ('Cooperation on energy security,.json', 'stability andEU𐄂',
               'EU restrictive-measures’25.000', 'A replacement � appeared.', 'sovereignty and|peaceful|settlement.')
        for value in bad:
            with self.subTest(value=value):
                self.assertTrue(unsupported_copy_artifacts('Ordinary complete source.', {'ticker_message': value}))
                self.assertEqual(unsupported_copy_artifacts(value, {'ticker_message': value}), [])
        for value in ('Croatia supports Bosnia and Herzegovina’s EU path.',
                      'The JSON file lists 25,000 records.', '2027–2029 funding totals €25.000.'):
            self.assertEqual(unsupported_copy_artifacts('Complete source.', {'english_summary': value}), [])

    def test_garbled_model_copy_stops_after_one_request_without_retry(self):
        for field in ('short_english_summary', 'ticker_message'):
            response={'status':'completed','output_text':json.dumps({
                'evidence_quote':'AI cyber risk.', 'short_rationale':'AI threatens networks.',
                'short_english_summary':'Canada warns of AI cyber risks.',
                'ticker_message':'Canada warns of AI cyber risks.', field:'Cooperation on energy security,.json'})}
            with self.subTest(field=field), patch.dict(os.environ,OPENAI_API_KEY='test'), patch.object(
                    c.urllib.request,'urlopen',return_value=io.BytesIO(json.dumps(response).encode())) as request:
                with self.assertRaisesRegex(c.ModelOutputError,'unsupported_generated_copy_artifact'):
                    c.ask_openai('AI cyber risk.',False,ai_review=True)
            self.assertEqual(request.call_count,1)

    def test_ai_scope_and_prospective_risk_examples_reach_existing_review_stages(self):
        modes=({}, {'classification':False,'topic_review':True},
               {'classification':False,'topic_candidates':{'artificial_intelligence':'AI cyber risk.'}},
               {'classification':False,'ai_review':True})
        for mode in modes:
            with self.subTest(mode=mode), patch.dict(os.environ,OPENAI_API_KEY='test'), patch.object(
                    c.urllib.request,'urlopen',side_effect=RuntimeError('capture')) as request:
                with self.assertRaises(RuntimeError):c.ask_openai('Complete official source.',**mode)
            payload=json.dumps(json.loads(request.call_args.args[0].data),ensure_ascii=False)
            self.assertIn('funding research on AI adoption or business growth',payload)
            self.assertIn('never turn the forecast into a claim that AI caused an existing cyber breach',payload)
            self.assertEqual(request.call_count,1)

    def test_period_rules_reach_existing_model_stages_without_extra_requests(self):
        source = 'Each donor contributes 90 million over 2027–2029, totaling 180 million.'
        modes = ({}, {'classification':False}, {'classification':False,'summary_only':True},
                 {'classification':False,'topic_review':True},
                 {'classification':False,'topic_candidates':{'technology_supply_chains':source}},
                 {'classification':False,'ai_review':True})
        for kwargs in modes:
            with self.subTest(kwargs=kwargs), patch.dict(os.environ,OPENAI_API_KEY='no-network'), patch(
                    'urllib.request.urlopen',side_effect=RuntimeError('capture')) as request:
                with self.assertRaises(RuntimeError):c.ask_openai(source,**kwargs)
                payload=json.loads(request.call_args.args[0].data)
                self.assertIn(COPY_FACT_GUIDANCE,json.dumps(payload,ensure_ascii=False))
                self.assertEqual(request.call_count,1)
        with patch.dict(os.environ,OPENAI_API_KEY='no-network'), patch(
                'urllib.request.urlopen',side_effect=RuntimeError('capture')) as request:
            with self.assertRaises(RuntimeError):audit.audit_model(source,{'id':'period','url':'https://example.test'})
            self.assertIn(COPY_FACT_GUIDANCE,json.dumps(json.loads(request.call_args.args[0].data),ensure_ascii=False))
            self.assertEqual(request.call_count,1)

    def test_Iceland_period_correction_is_bound_idempotent_and_preserves_labels(self):
        root=Path(__file__).resolve().parents[1]
        correction=next(x for x in json.loads((root/'data/government_corrections.json').read_text())
                        if x['id']=='30e9d71a8f1e33eb87e2')
        receipt=json.loads((root/'data/government-funding-period-review-2026-12-05.json').read_text())
        item={'id':correction['id'],'url':correction['source_url'],
              'title':'Fullt hús á ráðstefnu um menningu og listir á Vestfjörðum',
              'published_at':'2026-12-04T00:00:00+00:00','published_date':'2026-12-04',
              'source_text_chars':3113,'translated_text_chars':3552,'topics':[],
              'relevance':'not_related','ticker_message':'Existing correct ticker.',
              'english_summary':receipt['fault']['before']}
        self.assertIn('annually',item['english_summary'])
        self.assertEqual(apply_confirmed_corrections([item],[correction]),([item['id']],[]))
        self.assertEqual(item['english_summary'],receipt['fault']['after'])
        self.assertIn('over 2027–2029',item['english_summary'])
        self.assertNotIn('annually',item['english_summary'])
        self.assertEqual(item['topics'],[]);self.assertEqual(item['relevance'],'not_related')
        self.assertEqual(item['published_date'],'2026-12-04')
        self.assertEqual(item['ticker_message'],'Existing correct ticker.')
        self.assertFalse(item['human_reviewed'])
        corrected=copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item],[correction]),([item['id']],[]))
        self.assertEqual(item,corrected)
        for changed in ({'human_reviewed':True},{'source_text_sha256':'source-changed'},
                        {'published_at':'2026-12-05T00:00:00+00:00'}):
            held={**item,**changed};before=copy.deepcopy(held)
            self.assertEqual(apply_confirmed_corrections([held],[correction]),([],[item['id']]))
            self.assertEqual(held,before)

    def test_complete_source_list_controls_count_not_unrelated_numbers(self):
        source=SOURCE+' Last year the office had nine projects.'
        issues=copy_fact_issues(source,{'ticker_message':'China announces ambassador appointments to nine countries.'})
        self.assertEqual(len(issues),1)
        self.assertIn('2 countries',issues[0]['explanation'])
        self.assertEqual(copy_fact_issues(source,{'english_summary':'The president appointed two ambassadors.'}),[])
        self.assertEqual(copy_fact_issues(source,{'ticker_message':'Appointments to 2 countries announced.'}),[])

    def test_bad_model_count_is_held_after_one_request(self):
        response={'status':'completed','output_text':json.dumps({'short_english_summary':'The president appointed three ambassadors.'})}
        with patch.dict(os.environ,OPENAI_API_KEY='test'), patch.object(c.urllib.request,'urlopen',return_value=io.BytesIO(json.dumps(response).encode())) as request:
            with self.assertRaisesRegex(c.ModelOutputError,'copy_count_contradicts_complete_source_list'):
                c.ask_openai(SOURCE,False,summary_only=True)
        self.assertEqual(request.call_count,1)

    def test_partial_list_and_unrelated_programme_counts_are_not_rejected(self):
        self.assertIsNone(enumeration_facts(SOURCE.replace('the following ambassadors','several ambassadors, including')))
        self.assertEqual(copy_fact_issues('Six governors rejected scholarships; 22 declined foster accounts.',
            {'summary':'Six rejected scholarships and 22 had not joined foster accounts.'}),[])
        self.assertEqual(copy_fact_issues('46 homes at A and 3 at B.',{'summary':'49 homes at A and B.'}),[])

    def test_people_and_unique_destinations_are_distinct(self):
        source=SOURCE.replace('Bahrain','Afghanistan')
        self.assertEqual(enumeration_facts(source)['ambassadors'],2)
        self.assertEqual(enumeration_facts(source)['countries'],1)
        self.assertEqual(copy_fact_issues(source,{'summary':'The president appointed two ambassadors.'}),[])
        self.assertTrue(copy_fact_issues(source,{'ticker_message':'Ambassador appointments to two countries.'}))

    def test_dual_accreditation_does_not_confuse_people_and_countries(self):
        source=SOURCE.replace('Bahrain','Italy and San Marino')
        self.assertEqual(enumeration_facts(source)['ambassadors'],2)
        self.assertIsNone(enumeration_facts(source)['countries'])
        self.assertEqual(copy_fact_issues(source,{'summary':'The president appointed two ambassadors.',
                                                'ticker_message':'Ambassador appointments to three countries.'}),[])
        self.assertTrue(copy_fact_issues(source,{'summary':'The president appointed three ambassadors.'}))

    def test_fabricated_truncation_marker_is_not_a_completed_translation(self):
        marker='[The source text ends here.]'
        self.assertTrue(invented_translation_notice('The complete source has more paragraphs.',marker+' More invented text.'))
        self.assertFalse(invented_translation_notice('The author quoted '+marker,marker))
        self.assertFalse(invented_translation_notice('Ordinary source.','He paused… then continued.'))
        with patch.object(c,'ask_openai',return_value={'english_translation':marker,'short_english_summary':'Summary.'}) as model:
            with self.assertRaisesRegex(c.ModelOutputError,'invented_translation_truncation_notice'):
                c.translate_document('Full article with the actual ending.')
        self.assertEqual(model.call_count,1)

    def test_corrupt_cached_translation_is_held_without_any_model_replay(self):
        source='Full source with an ending.'
        import os
        key=hashlib.sha256((os.getenv('GOVERNMENT_MODEL','gpt-6-luna')+'\ntranslation-v2\n'+source).encode()).hexdigest()
        checkpoint={key:{'english_translation':'[The source text ends here.]','short_english_summary':'Summary.'}}
        with patch.object(c,'ask_openai') as model:
            with self.assertRaisesRegex(c.ModelOutputError,'cached_translation_contains'):
                c.translate_document(source,checkpoint)
        model.assert_not_called()
        self.assertIn(key,checkpoint)

    def test_overlong_confirmation_reuses_only_exact_final_topic_set(self):
        source='A strategic water reserve protects supply.'
        review={'topics':['water'],'topic_checks':{'water':source},'evidence_status':'reported',
                'short_rationale':'The reserve protects water supply.','ticker_message':'Government creates a strategic water reserve.'}
        confirmation={'confirmed_topics':['water'],'short_rationale':'The reserve protects water supply.',
                      'ticker_message':'word '*25}
        first={'topics':['artificial_intelligence'],'ticker_message':'Unsupported AI claim.'}
        with patch.object(c,'ask_openai',side_effect=[review,confirmation]) as model:
            result=c.review_topic_coverage(source,first)
        self.assertEqual(result['topics'],['water'])
        self.assertEqual(result['ticker_message'],review['ticker_message'])
        self.assertEqual(model.call_count,2)
        review['ticker_message']='word '*25
        with patch.object(c,'ask_openai',side_effect=[review,confirmation]):
            with self.assertRaisesRegex(c.TopicCoverageError,'topic_confirmation_invalid_ticker') as held:
                c.review_topic_coverage(source,first)
        self.assertEqual(held.exception.diagnostics['ticker_words'],25)
        self.assertEqual(held.exception.diagnostics['confirmed_topics'],['water'])

    def test_rationale_rejection_has_its_own_diagnostic(self):
        review={'topics':['water'],'topic_checks':{'water':'Water protection.'},'evidence_status':'reported',
                'short_rationale':'Protect water.','ticker_message':'Protect water.'}
        final={'confirmed_topics':['water'],'short_rationale':'','ticker_message':'Protect water.'}
        with patch.object(c,'ask_openai',side_effect=[review,final]):
            with self.assertRaisesRegex(c.TopicCoverageError,'topic_confirmation_invalid_rationale'):
                c.review_topic_coverage('Water protection.',{'topics':[]})

    def test_reviewed_translation_repair_is_source_bound_private_and_idempotent(self):
        before='First. [The source text ends here.] Last.';after='First. Full middle. Last.'
        correction={'id':'held','review_origin':'source_reviewed_agent','source_text_sha256':'original',
            'reviewed_source_sha256':'original','translated_text_chars':len(after),
            'resolves_classification_error':'topic_review_invalid_rationale_or_ticker',
            'relevance':'related','topics':['artificial_intelligence'],
            'translation_repair':{'source_text_sha256':'original',
                'input_sha256':hashlib.sha256(before.encode()).hexdigest(),
                'output_sha256':hashlib.sha256(after.encode()).hexdigest(),
                'replacements':[{'before':'[The source text ends here.]','after':'Full middle.'}]}}
        private={'id':'held','source_text_sha256':'original','english_translation':before,
                 'classification_error':'topic_review_invalid_rationale_or_ticker','translation_checkpoint':{'old':'damaged'}}
        self.assertEqual(apply_confirmed_corrections([private],[correction]),(['held'],[]))
        self.assertEqual(private['english_translation'],after)
        self.assertNotIn('translation_checkpoint',private)
        self.assertEqual(apply_confirmed_corrections([private],[correction]),(['held'],[]))
        public={'id':'held','source_text_sha256':'original'}
        self.assertEqual(apply_confirmed_corrections([public],[correction]),(['held'],[]))
        self.assertNotIn('english_translation',public)
        changed={'id':'held','source_text_sha256':'original','english_translation':'A different accepted draft.'}
        self.assertEqual(apply_confirmed_corrections([changed],[correction]),([],['held']))
        self.assertEqual(changed['english_translation'],'A different accepted draft.')
        signed={'id':'held','human_reviewed':True,'english_translation':before}
        self.assertEqual(apply_confirmed_corrections([signed],[correction]),([],['held']))

    def test_copy_policy_invalidates_audit_cache(self):
        item={'id':'x','country_code':'CN','url':'https://example.test','title':'Example'}
        before=audit.audit_fingerprint(item)
        with patch.object(audit,'COPY_FACT_GUIDANCE',audit.COPY_FACT_GUIDANCE+' Changed numeric rule.'):
            self.assertNotEqual(before,audit.audit_fingerprint(item))

class TickerLimitTests(unittest.TestCase):
    def test_limit_in_generation_and_cache(self):
        from government_copy_contract import fused_copy_artifacts, unsupported_copy_artifacts
        path = Path(__file__).resolve().parents[1] / 'data/government_corrections.d/2026-12-18-ticker-endings.json'
        rows = json.loads(path.read_text())
        self.assertEqual(len(rows), 13)
        for check in (fused_copy_artifacts, unsupported_copy_artifacts):
            for row in rows:
                with self.subTest(check=check.__name__, item=row['id']):
                    self.assertTrue(check('', row['copy_before']))
                    self.assertFalse(check('', {'ticker_message': row['ticker_message']}))
            term = 'electroencephalography'
            self.assertFalse(check(term, {'ticker_message': 'word ' * 17 + term + '.'}))
            self.assertFalse(check('', {'ticker_message': 'word ' * 16 + term + '.'}))


if __name__=='__main__':unittest.main()
