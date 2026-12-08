"""Rejected revisions stay private and provider holds span review pipelines."""
import copy
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from government_reviews import public_government_item, PRIVATE_CHECKPOINT_FIELDS
from government_copy_contract import unsupported_copy_artifacts
import audit_government_sources as audit
import collect_government_news as collector


class FailedRevisionPublication(unittest.TestCase):
    def item(self):
        return {'id':'held-id','title':'Official statement','url':'https://example.test/source',
            'published_date':'2026-10-01','classification_status':'needs_review',
            'source_revision_pending':True,'human_reviewed':False,
            'english_summary':'Unaccepted summary','ticker_message':'Unaccepted ticker',
            'short_rationale':'Unaccepted rationale','topics':['artificial_intelligence'],
            'related':True,'confidence':1,'evidence_quote':'Unaccepted quotation',
            'text':'Exact private native source','english_translation':'Exact private translation',
            'translation_checkpoint':{'chunks':[{'text':'retained'}]},
            'classification_diagnostics':{'policy_denial':True,'stage':'topic_review',
                'source_sha256':'pinned-sha','request':'private request','output':'private rejected output'}}

    def test_held_revision_keeps_identity_but_never_publishes_unaccepted_copy(self):
        item=self.item();before=copy.deepcopy(item);public=public_government_item(item)
        for field in ('id','title','url','published_date','classification_status','source_revision_pending'):
            self.assertEqual(public[field],item[field])
        for field in PRIVATE_CHECKPOINT_FIELDS | {'english_summary','ticker_message','short_rationale',
                                                    'topics','related','confidence','evidence_quote'}:
            self.assertNotIn(field,public)
        self.assertEqual(public['model_evaluation_hold'],{'reason':'provider_policy_denial',
                         'stage':'topic_review','input_sha256':'pinned-sha'})
        self.assertEqual(public_government_item(public),public)
        self.assertEqual(item,before)

    def test_accepted_copy_and_human_reviews_are_preserved(self):
        item=self.item();item.pop('source_revision_pending');public=public_government_item(item)
        self.assertEqual(public['english_summary'],item['english_summary'])
        self.assertEqual(public['topics'],item['topics'])
        item['source_revision_pending']=True;item['human_reviewed']=True
        self.assertEqual(public_government_item(item)['english_summary'],item['english_summary'])
        ordinary={'id':'accepted','english_summary':'Approved copy','topics':['migration'],'human_reviewed':True}
        self.assertEqual(public_government_item(ordinary),ordinary)

    def test_private_and_public_provider_holds_never_fetch_or_call_any_model(self):
        for item in (self.item(),public_government_item(self.item())):
            self.assertTrue(audit.held_model_input(item,{},{}))
            self.assertTrue(collector.ai_model_review_held(item))
            with patch.object(audit,'article_text') as source, patch.object(audit,'audit_model') as model:
                with self.assertRaises(audit.AuditEvaluationError):audit.audit_one(item)
            source.assert_not_called();model.assert_not_called()
            with patch.object(collector,'ask_openai') as provider:
                with self.assertRaises(collector.ModelProcessingError):collector.review_saved_ai_announcement(item)
            provider.assert_not_called()
        self.assertTrue(audit.held_model_input({'source_revision_pending':True},{},{}))

    def test_fused_AI_words_are_rejected_without_rejecting_valid_or_literal_source_words(self):
        bad='The Regents urged accountableuseofartificialintelligenceandothertechnologies.'
        self.assertTrue(unsupported_copy_artifacts('',{'short_english_summary':bad}))
        self.assertFalse(unsupported_copy_artifacts(bad,{'short_english_summary':bad}))
        self.assertFalse(unsupported_copy_artifacts('',{'short_english_summary':'OpenAI and artificial intelligence.'}))

    def test_collection_and_rebuild_use_same_publication_gate(self):
        for file in ('collect_government_news.py','build_site.py'):
            self.assertIn('public_government_item(item)',(ROOT/'scripts'/file).read_text())
        self.assertIn('source_revision_pending',(ROOT/'scripts/government_display.py').read_text())


if __name__=='__main__':unittest.main()
