"""Exercise the reported count, translation and held-review failure paths."""
import copy
import hashlib
import io
import os
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_government_news as c
import audit_government_sources as audit
from government_copy_contract import copy_fact_issues, enumeration_facts, invented_translation_notice
from government_reviews import apply_confirmed_corrections

SOURCE = ('The president has appointed the following ambassadors. '
          'Xu Wei was appointed ambassador to Afghanistan, replacing Zhao Xing. '
          'Liu Jun was appointed ambassador to Bahrain, replacing Ni Ruchi.')

class CopyContractTests(unittest.TestCase):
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

if __name__=='__main__':unittest.main()
