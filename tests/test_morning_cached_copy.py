"""All-topic cached copy detection never makes or releases model requests."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import audit_government_sources as audit
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections


class MorningCachedCopy(unittest.TestCase):
    def test_observed_errors_on_non_ai_records_are_flagged_without_models_or_source_approval(self):
        items=[{'id':'EE','country_code':'EE','topics':[],
                'english_summary':'The full report,-informed,by-December’s-end.'},
               {'id':'SE','topics':['health_biosecurity'],'human_reviewed':True,
                'english_summary':'Deaths linked to antibiotic-resistantance-related?'}]
        before=copy.deepcopy(items)
        with patch.object(audit,'audit_model') as model,patch.object(audit,'article_text') as source:
            result=audit.cached_copy_integrity(items)
        model.assert_not_called();source.assert_not_called();self.assertEqual(items,before)
        self.assertEqual(set(result['findings']),{'EE','SE'})
        self.assertEqual(result['checked_records'],2);self.assertEqual(result['model_requests'],0)
        self.assertFalse(result['source_review_complete']);self.assertTrue(result['findings']['SE']['human_reviewed'])
        self.assertEqual(audit.cached_copy_integrity(items),result)

    def test_source_literal_exemption_and_good_public_health_copy(self):
        for bad in ['report,-informed,by-December’s-end','antibiotic-resistantance-related?']:
            self.assertTrue(unsupported_copy_artifacts('',{'short_english_summary':bad}))
            self.assertFalse(unsupported_copy_artifacts(bad,{'short_english_summary':bad}))
        self.assertFalse(unsupported_copy_artifacts('',{'short_english_summary':
            'The full report is due by December’s end. The goal is to reduce deaths linked to antibiotic resistance.'}))

    def test_audit_policy_denial_stays_held_after_a_record_or_prompt_change(self):
        self.assertTrue(audit.held_model_input({'id':'NL','english_summary':'Reviewed correction'},
            {'outcome':'evaluation_incomplete','record_fingerprint':'an older record'},
            {'diagnostics':{'policy_denial':True}}))

    def test_source_bound_corrections_change_only_reviewed_summary_and_hash(self):
        ids={'7f7b5e37b28153ddbf63','95542c463492576b04b0'}
        rows=[x for x in json.loads((ROOT/'data/government_corrections.json').read_text()) if x['id'] in ids]
        self.assertEqual(len(rows),2)
        for row in rows:
            item={**row['reviewed_identity'],'id':row['id'],'classification_status':'provisional',
                'english_summary':row['metadata_before']['english_summary'],
                'topics':['preserved'],'human_reviewed':False,'ai_announcement':{'status':'excluded'},
                'translation_checkpoint':{'failed_input':'preserved'}}
            before=copy.deepcopy(item);expected=copy.deepcopy(item)
            expected.update(row['metadata_after'],source_text_sha256=row['source_text_sha256'])
            self.assertEqual(apply_confirmed_corrections([item],[row]),([item['id']],[]))
            self.assertEqual(item,expected)
            self.assertEqual(apply_confirmed_corrections([item],[row]),([item['id']],[]))
            protected=copy.deepcopy(before);protected['human_reviewed']=True;saved=copy.deepcopy(protected)
            self.assertEqual(apply_confirmed_corrections([protected],[row]),([],[item['id']]))
            self.assertEqual(protected,saved)


if __name__=='__main__':unittest.main()
