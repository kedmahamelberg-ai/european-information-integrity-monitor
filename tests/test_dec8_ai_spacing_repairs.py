"""Source-bound spacing repairs do not release classification/AI failure holds."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from government_reviews import apply_confirmed_corrections
from government_copy_contract import unsupported_copy_artifacts
import audit_government_sources as audit
import collect_government_news as collector


class AISpacingRepairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.repairs=[x for x in json.loads((ROOT/'data/government_corrections.json').read_text())
                     if x['id'] in {'7d6ffe9917e55379db00','d1d09ccdf0ad52ea7c34'}]

    def item(self,review):
        summary=review.get('metadata_before',{}).get('english_summary','Existing summary.')
        verdict=copy.deepcopy(review.get('ai_announcement_before',{
            'status':'included','headline':'Responsible AI in schools',
            'summary':'The plan sets principles for responsible AI use in schools.','evidence_quote':'Unchanged AI evidence.'}))
        return {**review['reviewed_identity'],'id':review['id'],
                'country_code':'PT' if review.get('ai_copy_only') else 'NL',
                'classification_status':'needs_review' if review.get('ai_copy_only') else 'provisional',
                **({'classification_error':'unsupported_generated_copy_artifact'} if review.get('ai_copy_only') else {}),
                'human_reviewed':False,'topics':['unchanged_topic'],'roles':[],
                'viewpoints':[],'english_summary':summary,'ai_announcement':verdict,
                'ai_announcement_review_version':1,
                'translation_checkpoint':{'private-held-input':{'pending':True}}}

    def test_exact_copy_changes_leave_all_other_fields_and_private_holds_unchanged(self):
        self.assertEqual(len(self.repairs),2)
        for review in self.repairs:
            item=self.item(review);expected=copy.deepcopy(item)
            if review.get('ai_copy_only'):expected['ai_announcement']=copy.deepcopy(review['ai_announcement'])
            else:expected.update(review['metadata_after'],source_text_sha256=review['source_text_sha256'])
            with patch.object(collector,'ask_openai') as provider:
                self.assertEqual(apply_confirmed_corrections([item],[review]),([item['id']],[]))
                self.assertEqual(apply_confirmed_corrections([item],[review]),([item['id']],[]))
            provider.assert_not_called();self.assertEqual(item,expected)
            self.assertNotIn('source_reviewed',item)

    def test_fused_words_are_rejected_and_cached_AI_copy_checked_without_a_model(self):
        before=[self.item(x) for x in self.repairs];old=copy.deepcopy(before)
        with patch.object(audit,'audit_model') as model:
            result=audit.ai_copy_integrity(before)
        model.assert_not_called();self.assertEqual(before,old)
        self.assertEqual(set(result['findings']),{x['id'] for x in before})
        for review,item in zip(self.repairs,before):apply_confirmed_corrections([item],[review])
        self.assertEqual(audit.ai_copy_integrity(before)['findings'],{})

    def test_new_copy_guard_keeps_correct_spacing_names_and_literal_source_text(self):
        for value in ['responses toAI-relatedchallenges.','alternatives to,andgreateraccountabilityfor,BigTech.']:
            self.assertTrue(unsupported_copy_artifacts('',{'short_english_summary':value}))
            self.assertFalse(unsupported_copy_artifacts(value,{'short_english_summary':value}))
        for value in ['OpenAI and the forum discuss AI-related challenges.',
                      'The plan calls for alternatives to Big Tech and greater supplier accountability.']:
            self.assertFalse(unsupported_copy_artifacts('',{'short_english_summary':value}))

    def test_changed_source_signed_decision_or_different_failure_is_never_overwritten(self):
        review=next(x for x in self.repairs if x.get('ai_copy_only'))
        for key,value in [('human_reviewed',True),('url','https://example.invalid'),
                          ('classification_error','http_400_invalid_prompt'),
                          ('source_revision_pending',True),
                          ('ai_announcement_attempt',{'status':'failed','source':'Pinned failed input'})]:
            item=self.item(review);item[key]=value;before=copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item],[review]),([],[item['id']]))
            self.assertEqual(item,before)

    def test_summary_copy_review_cannot_change_qualification_quote_headline_or_labels(self):
        original=next(x for x in self.repairs if x.get('ai_copy_only'))
        for change in [('status','excluded'),('evidence_quote','Invented AI quotation'),
                       ('headline','A different headline')]:
            review=copy.deepcopy(original);review['ai_announcement'][change[0]]=change[1]
            item=self.item(original);before=copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item],[review]),([],[item['id']]))
            self.assertEqual(item,before)
        review=copy.deepcopy(original);review['topics']=[];item=self.item(original);before=copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item],[review]),([],[item['id']]))
        self.assertEqual(item,before)


if __name__=='__main__':unittest.main()
