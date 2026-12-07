"""Exercise opposite decisions under the existing proposition-first threshold."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import collect_government_news as collector
from government_reviews import apply_confirmed_corrections


class ProtectionEnergyReviewTests(unittest.TestCase):
    def setUp(self):
        self.fixture=json.loads((ROOT/'tests/fixtures/government-collective-protection-energy-source-review.json').read_text())

    def test_exact_sources_support_the_reviewed_protection_and_routine_generation_distinction(self):
        for correction in self.fixture['repairs']:
            row=self.fixture['sources'][correction['id']]
            self.assertEqual(hashlib.sha256(row['text'].encode()).hexdigest(),correction['reviewed_source_sha256'])
            self.assertEqual(correction['reviewed_source_sha256'],row['saved_record']['source_text_sha256'])
        ca=self.fixture['sources']['77c4d4e3922a374fa23a']['text']
        self.assertIn('prevent and end gender-based violence, strengthen protections',ca)
        self.assertIn('National Action Plan to End Gender-Based Violence, starting in 2027-2028',ca)
        self.assertIn('148 women and girls were killed violently in Canada',ca)
        correction=next(c for c in self.fixture['repairs'] if c['topics'])
        self.assertEqual(correction['topics'],['civil_protection'])
        self.assertIn(correction['evidence_quote'],ca)
        kz=next(c for c in self.fixture['repairs'] if not c['topics'])
        self.assertEqual(kz['relevance'],'not_related')
        self.assertEqual(kz['evidence_quote'],'')
        ch=self.fixture['sources']['655e6df94062450118a7']
        self.assertIn('Das gefährdet auch unbeteiligte Dritte',ch['text'])
        self.assertIn('präventive Kontrollen',ch['text'])
        self.assertIn('civil_protection',ch['saved_record']['topics'])

    def test_source_corrections_preserve_copy_other_fields_private_holds_and_signed_decisions(self):
        for correction in self.fixture['repairs']:
            item=copy.deepcopy(self.fixture['sources'][correction['id']]['saved_record'])
            item['translation_checkpoint']={'held_summary':{'pending':True}}
            history=correction.get('summary_failure_provenance')
            if history:
                key=history['checkpoint_key']
                item['translation_checkpoint'].update({
                    'source_bound_summary_previous':{key:{'pending':True}},
                    key:{'short_english_summary':history['reviewed_summary']}})
            item['ai_announcement_attempt']={'status':'failed','source':'unchanged private seed'}
            before=copy.deepcopy(item)
            applied,stale=apply_confirmed_corrections([item],[correction]);self.assertEqual((applied,stale),([item['id']],[]))
            allowed={'topics','relevance','related','primary_narrative','secondary_narratives',
                     'short_rationale','evidence_quote','human_reviewed','source_reviewed'}
            changes={k for k in set(before)|set(item) if before.get(k)!=item.get(k)}
            self.assertTrue(changes<=allowed,changes)
            self.assertEqual(item['english_summary'],before['english_summary'])
            self.assertEqual(item['ticker_message'],before['ticker_message'])
            self.assertEqual(item['classification_status'],'provisional')
            self.assertFalse(item['human_reviewed'])
            self.assertEqual(item['translation_checkpoint'],before['translation_checkpoint'])
            self.assertEqual(item['ai_announcement_attempt'],before['ai_announcement_attempt'])
            self.assertEqual(apply_confirmed_corrections([item],[correction]),([item['id']],[]))
            for change in [{'human_reviewed':True},{'source_text_sha256':'f'*64},
                           {'topics':['military_defence']}]:
                held={**before,**change};original=copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held],[correction]),([],[held['id']]))
                self.assertEqual(held,original)

    def test_later_topic_review_retains_exact_prior_summary_failure_provenance(self):
        rows=json.loads((ROOT/'data/government_corrections.json').read_text())
        item=copy.deepcopy(self.fixture['sources']['77c4d4e3922a374fa23a']['saved_record'])
        item.pop('translation_checkpoint',None)
        repair=next(r for r in self.fixture['repairs'] if r['id']==item['id'])
        history=repair['summary_failure_provenance']
        self.assertEqual(apply_confirmed_corrections([item],rows),([item['id']],[]))
        key=history['checkpoint_key']
        self.assertEqual(item['topics'],['civil_protection'])
        self.assertEqual(item['translation_checkpoint'],{
            'source_bound_summary_previous':{key:{'pending':True}},
            key:{'short_english_summary':history['reviewed_summary']}})
        for changed in [{'source_text_sha256':'f'*64},{'human_reviewed':True},
                        {'classification_status':'needs_review'}]:
            held={**self.fixture['sources'][item['id']]['saved_record'],**changed}
            before=copy.deepcopy(held)
            self.assertEqual(apply_confirmed_corrections([held],rows),([],[item['id']]))
            self.assertEqual(held,before)
        public=copy.deepcopy(self.fixture['sources'][item['id']]['saved_record'])
        apply_confirmed_corrections([public],rows,public=True)
        self.assertNotIn('translation_checkpoint',public)

    def test_current_collector_clarifies_both_directions_without_resetting_historical_audit_policy(self):
        from test_government_topic_contract import TopicContractTests
        fixture=TopicContractTests();answer=fixture.classification_answer()
        with patch.dict(collector.os.environ,OPENAI_API_KEY='test'),fixture.call_classifier(answer) as request:
            collector.ask_openai('The policy addresses AI misuse and water protection.')
        text=json.loads(request.call_args.args[0].data)['input'][0]['content']
        self.assertIn('Routine electricity-generation capacity',text)
        self.assertIn('national violence-prevention programme',text)
        self.assertIn('collective physical threat',text)
        import government_audit_backfill as backfill
        profile=json.loads((ROOT/'config/government_source_audit_backfill.json').read_text())
        self.assertEqual(backfill.policy_hash(),profile['policy_sha256'])
        self.assertEqual(collector.CLASSIFIER_PROMPT_VERSION,'government-hybrid-7')

    def test_conflicting_all_rejected_decision_requires_a_source_specific_reason_without_another_request(self):
        source='The complete official source describes a routine plant investment.'
        original={'topics':['energy'],'relevance':'related','roles':[],
                  'topic_evidence':{'energy':source},'evidence_quote':source,'short_rationale':'Generation supports energy.'}
        review={'topics':[],'topic_checks':{'energy':''},'short_rationale':'Routine generation alone is insufficient.'}
        for reason in ['',None,'No press release text was provided.']:
            final={'confirmed_topics':[],'short_rationale':reason,'ticker_message':''}
            before=copy.deepcopy(original)
            with patch.object(collector,'ask_openai',side_effect=[review,final]) as request:
                with self.assertRaisesRegex(collector.TopicCoverageError,'topic_rejection_invalid_rationale'):
                    collector.review_topic_coverage(source,original)
            self.assertEqual(request.call_count,2)
            self.assertEqual(original,before)
        final={'confirmed_topics':[],'short_rationale':'The source describes routine generation capacity without a security or essential-dependency connection.','ticker_message':''}
        with patch.object(collector,'ask_openai',side_effect=[review,final]):
            result=collector.review_topic_coverage(source,original)
        self.assertEqual(result['short_rationale'],final['short_rationale'])
        self.assertEqual(result['topics'],[])


if __name__=='__main__':
    unittest.main()
