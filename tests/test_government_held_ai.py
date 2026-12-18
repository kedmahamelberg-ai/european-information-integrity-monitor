import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import collect_government_news as gov
from government_reviews import apply_confirmed_corrections


class HeldAI(unittest.TestCase):
    def setUp(self):
        self.fix = json.loads((ROOT/'data/government_corrections.d/2026-12-15-uk-india-ai.json').read_text())[0]
        self.item = dict(id=self.fix['id'],url=self.fix['source_url'],
            title='PM meeting with Prime Minister Modi of India: 13 December 2026',
            published_at='2026-12-15T08:42:34+00:00',classification_status='needs_review',
            classification_error='unsupported_generated_copy_artifact',
            ai_announcement_review_version=1,
            ai_announcement={'status':'excluded','reason':'no_ai_in_saved_monitor_record'})

    def test_source_only_signal_requires_review(self):
        i=dict(self.item,text=self.fix['reviewed_source_text'])
        self.assertTrue(gov.reopen_unscreened_ai_evidence(i))
        with patch.object(gov,'article_text',return_value=i['text']), patch.object(
                gov,'review_ai_announcement',return_value={'status':'excluded'}) as model:
            self.assertEqual(gov.review_saved_ai_announcement(i),({'status':'excluded'},True))
            model.assert_called_once()
        for change in (dict(human_reviewed=True),dict(source_revision_pending=True),
                       dict(ai_announcement_attempt={'status':'failed'}),
                       dict(classification_diagnostics={'policy_denial':True}),
                       dict(text='A trade meeting.')):
            self.assertFalse(gov.reopen_unscreened_ai_evidence(
                {**self.item,'text':i['text'],**change}))

    def test_source_bound_verdict_preserves_hold(self):
        for public in (True,False):
            i=dict(self.item)
            if not public:
                i['text']=self.fix['reviewed_source_text']
                i['classification_diagnostics']=dict(stage='summary',source_text=i['text'],
                    source_sha256=self.fix['reviewed_source_sha256'],
                    request_sha256=self.fix['rejected_request_sha256'])
            for change in (dict(title='Changed'),dict(human_reviewed=True),
                           dict(source_revision_pending=True),dict(text='Changed'),
                           dict(classification_diagnostics={'policy_denial':True})):
                self.assertEqual(apply_confirmed_corrections([{**i,**change}],[self.fix],public=public)[0],[])
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([i],[self.fix],public=public),([i['id']],[]))
            self.assertEqual(i['classification_status'],'needs_review')
            self.assertEqual(i['ai_announcement']['status'],'included')
            self.assertEqual('classification_diagnostics' in i,not public)

    def test_complementary_strategy_is_background_even_when_quote_is_cropped(self):
        from government_copy_contract import ai_context_only
        fix = json.loads((ROOT/'data/government_corrections.d/2026-12-18-swiss-data.json').read_text())[0]
        before = fix['ai_announcement_before']
        quote = before['evidence_quote']
        for fragment in (quote, quote[quote.index("Strategie zum Einsatz"):]):
            with self.assertRaisesRegex(gov.ModelOutputError, "only_context"):
                gov.validate_ai_announcement_output(fix['reviewed_source_text'],
                    dict(before, substantive=True, evidence_quote=fragment))
        for action in (quote + " Der Bund finanziert jetzt ein KI-Projekt.",
                       "Das EDA setzt die Zusammenarbeit für den KI-Gipfel fort.",
                       "Her doctoral research focuses on digital platforms incorporating artificial intelligence tools."):
            self.assertFalse(ai_context_only(action))

    def test_action_must_be_about_ai(self):
        from government_copy_contract import ai_context_only
        rows=json.loads((ROOT/'data/government_corrections.d/2026-12-15-ai-context.json').read_text())
        self.assertEqual(len(rows),3)
        for row in rows:
            before=row['ai_announcement_before']
            self.assertTrue(ai_context_only(before['evidence_quote']))
            with self.assertRaisesRegex(gov.ModelOutputError,'only_context'):
                gov.validate_ai_announcement_output(row['reviewed_source_text'],dict(before,substantive=True))
        self.assertFalse(ai_context_only('The AI ministry will deploy AI to forecast water levels.'))
        self.assertFalse(ai_context_only('Жасанды интеллект министрлігі жасанды интеллект жүйесін іске қосты.'))
        self.assertFalse(ai_context_only(self.fix['reviewed_ai_announcement']['evidence_quote']))

    def test_source_mismatch_stays_held(self):
        i=dict(self.item,text=self.fix['reviewed_source_text'],
               ai_announcement_attempt={'status':'source_unverified'},
               ai_announcement={'status':'unverified','reason':'ValueError'})
        with patch.object(gov,'article_text',return_value='Changed'), patch.object(
                gov,'review_ai_announcement') as model:
            with self.assertRaisesRegex(ValueError,'retained_source_changed'):
                gov.review_saved_ai_announcement(i)
            model.assert_not_called()
            self.assertTrue(gov.ai_model_review_held(i))


class HeldTopicAI(unittest.TestCase):
    def setUp(self):
        self.fix = json.loads((ROOT / 'data/government_corrections.d/2026-12-18-us-chatbot.json').read_text())[0]
        self.item = dict(id=self.fix['id'], url=self.fix['source_url'],
            title='At Historic Pace, the Trump Administration Is Racking Up Big Wins on Security, Trade, Energy, and More',
            published_at='2026-12-17T21:17:16+00:00', classification_status='needs_review',
            classification_error='topic_checks_invalid_topic', text=self.fix['reviewed_source_text'],
            english_summary=self.fix['reviewed_summary'], ai_announcement_review_version=1,
            ai_announcement={'status':'excluded','reason':'no_ai_in_saved_monitor_record'})

    def test_retained_signal_is_independent_of_topic_hold(self):
        self.assertTrue(gov.ai_reference('Gemini SI chatbot'))
        self.assertFalse(gov.ai_reference('SI'))
        self.assertFalse(gov.ai_reference('the Gemini constellation'))
        self.assertTrue(gov.reopen_unscreened_ai_evidence(dict(self.item, text='Gemini chatbot')))
        for change in (dict(human_reviewed=True), dict(source_revision_pending=True),
                       dict(ai_announcement_attempt={'status':'failed'}),
                       dict(classification_diagnostics={'policy_denial':True})):
            self.assertFalse(gov.reopen_unscreened_ai_evidence({**self.item, **change}))

    def test_review_bound_to_held_source_preserves_security_decision(self):
        for public in (False, True):
            item = dict(self.item)
            if public:
                item.pop('text')
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item], [self.fix], public=public),
                                 ([item['id']], []))
                self.assertEqual(item['ai_announcement']['status'], 'included')
                self.assertEqual(item['classification_error'], 'topic_checks_invalid_topic')
                self.assertNotIn('topics', item)
        for change in (dict(text='changed'), dict(english_summary='changed'), dict(human_reviewed=True),
                       dict(classification_error='other'), dict(ai_announcement_attempt={'status':'failed'})):
            item = {**self.item, **change}
            self.assertEqual(apply_confirmed_corrections([item], [self.fix]), ([], [item['id']]))
