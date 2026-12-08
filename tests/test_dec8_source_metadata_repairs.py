"""Real source repairs must not promote partial QA or reset private inputs."""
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
from government_reviews import apply_confirmed_corrections
from government_copy_contract import copy_fact_issues


class SourceMetadataRepairsTests(unittest.TestCase):
    def setUp(self):
        self.cases=json.loads((ROOT/'tests/fixtures/dec8-source-metadata-repairs.json').read_text())

    def test_all_real_repairs_are_atomic_idempotent_and_leave_private_inputs_untouched(self):
        for case in self.cases:
            item=copy.deepcopy(case['private_record']);review=case['review']
            item['ai_announcement_attempt']={'status':'failed','fingerprint':'preserve-provider-input','request_number':2}
            item['translation_checkpoint']={'previous':{'pending':True}}
            expected=copy.deepcopy(item)
            if review.get('viewpoints_only'):
                expected.update(viewpoints=review['viewpoints'],viewpoint_structure=review['viewpoint_structure'])
            expected.update(case['expected_fields'],source_text_sha256=case['source_sha256'])
            if case['topic_review']:
                expected.update({k:review[k] for k in ('topics','short_rationale','ticker_message') if k in review})
                expected.update(related=True,primary_narrative=review['topics'][0],secondary_narratives=review['topics'][1:],
                                classification_status='provisional',human_reviewed=False,source_reviewed=True)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item],[review]),([item['id']],[]),item['id'])
                self.assertEqual(item,expected,item['id'])

    def test_signed_and_changed_native_sources_hold_every_field(self):
        for case in self.cases:
            for mutation in ('signed','changed_source','revision'):
                item=copy.deepcopy(case['private_record'])
                if mutation=='signed':item['human_reviewed']=True
                elif mutation=='changed_source':item['source_text_sha256']='f'*64
                else:
                    # General topic reviews retain their existing gate; the
                    # new partial metadata gate must also hold pending revisions.
                    if case['topic_review']:continue
                    item['source_revision_pending']=True;item['source_revision_sha256']='f'*64
                before=copy.deepcopy(item)
                self.assertEqual(apply_confirmed_corrections([item],[case['review']]),([],[item['id']]))
                self.assertEqual(item,before)

    def test_metadata_gate_rejects_topic_promotion_and_nonliteral_or_malformed_quotes(self):
        case=next(x for x in self.cases if x['review'].get('source_metadata_only') and 'viewpoints' in x['expected_fields'])
        for mutation in ('topics','quote','type','copy'):
            review=copy.deepcopy(case['review']);item=copy.deepcopy(case['private_record'])
            if mutation=='topics':
                review['metadata_before']['topics']=item['topics'];review['metadata_after']['topics']=['artificial_intelligence'];review['review_scope'].append('topics')
            elif mutation=='quote':review['metadata_after']['viewpoints'][0]['evidence_quote']='An invented continuous quotation not present in the official source.'
            elif mutation=='type':review['metadata_after']['viewpoints']='invalid'
            else:
                review['metadata_before']['english_summary']=item['english_summary'];review['metadata_after']['english_summary']='word '*46;review['review_scope'].append('english_summary')
            before=copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item],[review]),([],[item['id']]))
            self.assertEqual(item,before)

    def test_valid_country_codes_and_role_assignments_cannot_be_rewritten_by_metadata_gate(self):
        case=next(x for x in self.cases if x['private_record']['id']=='ec24c21551f67c52e670')
        for key,value in [('entity_code','OTHER'),('role','under_pressure')]:
            review=copy.deepcopy(case['review']);item=copy.deepcopy(case['private_record'])
            review['metadata_after']['roles'][0][key]=value
            before=copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item],[review]),([],[item['id']]))
            self.assertEqual(item,before)

    def test_conflicting_followup_cannot_partly_apply_earlier_viewpoint_repair(self):
        case=next(x for x in self.cases if 'source_metadata_followup' in x['review'])
        item=copy.deepcopy(case['private_record']);review=copy.deepcopy(case['review'])
        review['source_metadata_followup']['metadata_after']['evidence_quote']='Invented quotation to reject without a partial update.'
        before=copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item],[review]),([],[item['id']]))
        self.assertEqual(item,before)


class FaroeseOfficeGuardTests(unittest.TestCase):
    def setUp(self):
        cases=json.loads((ROOT/'tests/fixtures/dec8-source-metadata-repairs.json').read_text())
        self.case=next(x for x in cases if x['private_record']['id']=='f9e0e7eb07b8e1057bbe')
        self.source=self.case['review']['reviewed_source_text']

    def test_actual_wrong_title_is_held_and_correct_office_and_unrelated_lawyers_stay(self):
        bad=self.case['private_record']['english_summary'];good=self.case['expected_fields']['english_summary']
        self.assertTrue(copy_fact_issues(self.source,{'english_summary':bad}))
        self.assertEqual(copy_fact_issues(self.source,{'english_summary':good}),[])
        self.assertEqual(copy_fact_issues('A lawyer from the Faroe Islands discussed a court case.',{'english_summary':'A Faroese lawyer discussed a court case.'}),[])

    def test_rejected_cached_translation_is_not_replayed_or_erased(self):
        bad=self.case['private_record']['english_summary']
        key=hashlib.sha256((os.getenv('GOVERNMENT_MODEL','gpt-6-luna')+'\ntranslation-v2\n'+self.source).encode()).hexdigest()
        checkpoint={key:{'english_translation':bad,'short_english_summary':bad}}
        before=copy.deepcopy(checkpoint)
        with patch.object(collector,'ask_openai',side_effect=AssertionError('no model replay')):
            with self.assertRaisesRegex(collector.ModelOutputError,'cached_translation_source_fact_conflict'):
                collector.translate_document(self.source,checkpoint)
        self.assertEqual(checkpoint,before)

    def test_fresh_mistranslation_cannot_be_saved_as_completed_translation(self):
        bad=self.case['private_record']['english_summary'];checkpoint={}
        with patch.object(collector,'ask_openai',return_value={'english_translation':bad,'short_english_summary':bad}) as model:
            with self.assertRaisesRegex(collector.ModelOutputError,'translation_source_fact_conflict'):
                collector.translate_document(self.source,checkpoint)
        self.assertEqual(model.call_count,1)
        self.assertEqual(checkpoint,{})


if __name__=='__main__':unittest.main()
