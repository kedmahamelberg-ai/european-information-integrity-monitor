"""Literal evidence must not borrow the next numbered source item's marker."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from government_copy_contract import numbered_quote_prefix
from government_reviews import apply_confirmed_corrections
import collect_government_news as collector
import audit_government_sources as audit


class NumberedAIQuote(unittest.TestCase):
    source='11. Implement an AI assistant for service officers 12. Expand callbacks 13. Simplify forms'
    bad='Implement an AI assistant for service officers 12.'

    def test_only_the_proven_next_item_marker_is_removed(self):
        self.assertEqual(numbered_quote_prefix(self.source,self.bad),self.bad[:-4])
        self.assertEqual(numbered_quote_prefix(self.source,'11. '+self.bad),'11. '+self.bad[:-4])
        for source,quote in [('The AI office approved 12. Plans continue.','The AI office approved 12.'),
            ('11. The AI office approved 12. 12. Other measures 13. Final item','The AI office approved 12.'),
            ('AI plans end in 2030.','AI plans end in 2030.'),
            ('11. Implement an AI assistant. 13. Later item','Implement an AI assistant.')]:
            self.assertIsNone(numbered_quote_prefix(source,quote))

    def test_fresh_included_output_rejects_straddled_quote_without_changing_meaning(self):
        output={'substantive':True,'evidence_quote':self.bad,'headline':'Agency plans AI assistant',
                'summary':'The agency plans an AI assistant to help service officers.'}
        with self.assertRaisesRegex(collector.ModelOutputError,'numbered_item_boundary'):
            collector.validate_ai_announcement_output(self.source,output)
        output['evidence_quote']=self.bad[:-4]
        self.assertEqual(collector.validate_ai_announcement_output(self.source,output)['status'],'included')

    def test_cached_quotes_are_candidates_only_without_source_fetch_or_models(self):
        items=[{'id':'candidate','ai_announcement':{'status':'included','evidence_quote':self.bad,
                'headline':'Agency plans AI assistant','summary':'An AI assistant is planned.'}}]
        before=copy.deepcopy(items)
        with patch.object(audit,'audit_model') as model,patch.object(audit,'article_text') as source:
            result=audit.ai_copy_integrity(items)
        self.assertIn('candidate',result['findings']);self.assertFalse(result['source_review_complete'])
        self.assertEqual(result['model_requests'],0);self.assertEqual(items,before)
        model.assert_not_called();source.assert_not_called()

    def test_exact_review_changes_only_quote_and_preserves_every_other_field(self):
        row=next(x for x in json.loads((ROOT/'data/government_corrections.json').read_text())
                 if x.get('ai_quote_boundary_only'))
        item={**row['reviewed_identity'],'id':row['id'],'classification_status':'provisional',
              'ai_announcement':copy.deepcopy(row['ai_announcement_before']),
              'english_summary':'Preserved summary','topics':[],'human_reviewed':False,
              'translation_checkpoint':{'paid':'preserved'},'ai_announcement_review_version':1}
        before=copy.deepcopy(item);expected=copy.deepcopy(item);expected['ai_announcement']=row['ai_announcement']
        self.assertEqual(apply_confirmed_corrections([item],[row]),([item['id']],[]))
        self.assertEqual(item,expected)
        self.assertEqual(apply_confirmed_corrections([item],[row]),([item['id']],[]))
        for changes in [{'human_reviewed':True},{'source_revision_pending':True},
                        {'ai_announcement_attempt':{'status':'failed','source':'Pinned'}},
                        {'classification_diagnostics':{'policy_denial':True}}]:
            held={**copy.deepcopy(before),**changes};saved=copy.deepcopy(held)
            self.assertEqual(apply_confirmed_corrections([held],[row]),([],[held['id']]))
            self.assertEqual(held,saved)

    def test_quote_repair_cannot_change_status_headline_or_summary(self):
        row=next(x for x in json.loads((ROOT/'data/government_corrections.json').read_text())
                 if x.get('ai_quote_boundary_only'))
        for field,value in [('status','excluded'),('headline','New AI headline'),('summary','New AI summary')]:
            change=copy.deepcopy(row);change['ai_announcement'][field]=value
            item={**row['reviewed_identity'],'id':row['id'],'classification_status':'provisional',
                  'ai_announcement':copy.deepcopy(row['ai_announcement_before'])};before=copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item],[change]),([],[item['id']]))
            self.assertEqual(item,before)


if __name__=='__main__':unittest.main()
