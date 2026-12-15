import json
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
from collect_government_news import validate_ai_announcement_output,ModelOutputError
from government_reviews import apply_confirmed_corrections,load_confirmed_corrections
from government_copy_contract import ai_quote_only_discussion,fused_copy_artifacts

class ForumTests(unittest.TestCase):
    def test_native_heading_is_not_an_action(self):
        r=json.loads((ROOT/'data/government_corrections.d/2026-12-15-monaco-forum.json').read_text())[0]
        q=r['native_discussion_quote']
        with self.assertRaisesRegex(ModelOutputError,'evidence_only_discussion'):
            validate_ai_announcement_output(r['reviewed_source_text'],dict(substantive=True,evidence_quote=q,headline='AI forum',summary='AI forum.'))
        self.assertFalse(ai_quote_only_discussion(q+' Le gouvernement lance un programme de formation.'))
        item=dict(id=r['id'],url=r['source_url'],country_code='MC',
            title='Invest Monaco Forum De Monaco à Davos : éclairer les choix, ouvrir des perspectives',
            published_at='2026-12-10T23:00:00+00:00',classification_status='needs_review',
            classification_error='topic_review_ai_evidence_not_explicit',ai_announcement=r['ai_announcement_before'])
        for delta in ({},{'text':'changed'},{'human_reviewed':True},{'source_revision_pending':True},
                      {'ai_announcement_attempt':{'status':'failed'}},{'model_evaluation_hold':{'reason':'provider_policy_denial'}}):
            held={**item,'text':r['reviewed_source_text'],**delta}
            if not delta:held.pop('text')
            self.assertEqual(apply_confirmed_corrections([held],[r]),([],[r['id']]))
        for public in (True,False):
            row=dict(item) if public else dict(item,text=r['reviewed_source_text'])
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row],[r],public=public),([r['id']],[]))
                self.assertEqual(row['classification_error'],item['classification_error'])
                self.assertEqual(row['ai_announcement']['status'],'excluded')

    def test_summary_followups(self):
        load_confirmed_corrections(ROOT/'data/government_corrections.json')
        rows=json.loads((ROOT/'data/government_corrections.d/2026-12-15-summary-followup.json').read_text())
        self.assertEqual(len(rows),9)
        for r in rows:
            self.assertTrue(fused_copy_artifacts('',r['copy_before']))
            item=dict(r['reviewed_identity'],**r['copy_before'],id=r['id'],classification_status='provisional',
                      source_text_sha256=r['saved_source_text_sha256'])
            self.assertEqual(apply_confirmed_corrections([item],[r]),([r['id']],[]))
            self.assertFalse(fused_copy_artifacts('',{'english_summary':item['english_summary']}))
