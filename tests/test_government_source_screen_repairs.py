"""Source-proven archive and independent-AI recovery; never call a provider."""
import copy
import datetime as dt
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import collect_government_news as collector
import audit_government_sources as audit
from government_reviews import apply_confirmed_corrections

class SourceScreenRepairTests(unittest.TestCase):
    def test_Polish_archive_follows_literal_and_encoded_ampersands(self):
        def card(day,path,title):
            return f'<li><span class="date">{day}</span><div class="title"><a href="/web/premier/{path}">{title}</a></div></li>'
        def page(cards,next_link=''):
            return ('<div class="art-prev art-prev--near-menu"><ul>'+cards+'</ul></div>'+next_link).encode()
        country={'name':'Poland','iso2':'PL','url':'https://www.gov.pl/web/premier/komunikaty-cir'}
        start=dt.datetime(2026,10,23,tzinfo=collector.WARSAW)
        end=start+dt.timedelta(days=1)-dt.timedelta(microseconds=1)
        for amp in ('&','&amp;'):
            first=page(card('05.12.2026','new','New'),f'<a href="?page=2{amp}size=10">Next</a>')
            second=page(card('23.10.2026','statement','Joint statement')+card('20.10.2026','old','Old'))
            with self.subTest(amp=amp),patch.object(collector,'fetch',side_effect=[('page1',first),('page2',second)]) as read:
                rows,_=collector.discover_poland(country,start,end)
            self.assertEqual(read.call_count,2)
            self.assertEqual([x['url'] for x in rows],['https://www.gov.pl/web/premier/statement'])
            self.assertEqual(rows[0]['published_date'],'2026-10-23')

    def test_inflected_Polish_AI_is_a_source_signal_not_a_security_label(self):
        for phrase in ('sztuczna inteligencja','sztucznej inteligencji','sztuczną inteligencją',
                       'generatywnej sztucznej inteligencji'):
            self.assertTrue(collector.ai_reference('Badania w dziedzinie '+phrase),phrase)
        self.assertFalse(collector.ai_reference('Współpraca parlamentów i wymiana studentów.'))

    def test_full_source_audit_flags_only_legacy_copy_screen_as_candidate(self):
        source='Liderzy uzgodnili wspólne badania w dziedzinie sztucznej inteligencji i półprzewodników.'
        item={'id':'legacy','country_code':'PL','source_text_chars':len(source),'roles':[],
              'topics':[],'ai_announcement':{'status':'excluded','reason':'no_ai_in_saved_monitor_record'}}
        with patch.object(audit,'article_text',return_value=source),patch.object(audit,'audit_model',return_value=[]) as model:
            issues=audit.audit_one(item)
        self.assertEqual(model.call_count,1) # Existing audit call, no second AI judgment.
        self.assertEqual([i['field'] for i in issues],['ai_announcement'])
        self.assertIn('incidental',issues[0]['explanation'])
        self.assertIn('sztucznej inteligencji',issues[0]['evidence'])
        completed={**item,'ai_announcement':{'status':'included'}}
        self.assertFalse(audit.supported_issue(completed,issues[0]))
        self.assertTrue(audit.supported_issue(item,issues[0]))
        self.assertEqual(item['topics'],[])
        for reason in ('no_explicit_ai_reference','incidental_ai_reference'):
            item['ai_announcement']['reason']=reason
            with patch.object(audit,'article_text',return_value=source),patch.object(audit,'audit_model',return_value=[]):
                self.assertEqual(audit.audit_one(item),[])

    def setUp(self):
        self.correction=next(x for x in json.loads((ROOT/'data/government_corrections.json').read_text())
                             if x['id']=='e35232e902a0bcc3e9d1')
        self.original={'id':self.correction['id'],'url':self.correction['source_url'],
            'title':'Wspólne oświadczenie Premierów Polski i Indii',
            'published_at':'2026-10-22T22:00:00+00:00','source_text_chars':14458,
            'translated_text_chars':12106,'classification_status':'provisional',
            'ai_announcement':{'status':'excluded','reason':'no_ai_in_saved_monitor_record'},
            'ai_announcement_review_version':1,'english_translation':'Old rewritten text.'}

    def test_source_review_repairs_general_AI_without_security_label_or_provider(self):
        item=copy.deepcopy(self.original)
        with patch.object(collector,'ask_openai') as provider:
            self.assertEqual(apply_confirmed_corrections([item],[self.correction]),([item['id']],[]))
        provider.assert_not_called()
        self.assertEqual(item['ai_announcement']['status'],'included')
        self.assertNotIn('artificial_intelligence',item['topics'])
        self.assertIn('joint artificial intelligence research',item['ai_announcement']['headline'])
        self.assertEqual(item['english_translation'],self.correction['translation_evidence']['english_translation'])
        self.assertFalse(item['human_reviewed'])
        unchanged=copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item],[self.correction]),([item['id']],[]))
        self.assertEqual(item,unchanged)

    def test_AI_repair_cannot_release_failures_or_replace_signed_or_completed_reviews(self):
        changes=[{'human_reviewed':True},{'source_text_sha256':'publisher changed'},
                 {'ai_announcement_attempt':{'status':'failed','source':'private retained seed'}},
                 {'ai_announcement_attempt':{'status':'started'}},
                 {'ai_announcement':{'status':'excluded','reason':'no_explicit_ai_reference'}},
                 {'ai_announcement':{'status':'excluded','reason':'incidental_ai_reference'}}]
        for change in changes:
            item={**copy.deepcopy(self.original),**change};before=copy.deepcopy(item)
            with self.subTest(change=change):
                self.assertEqual(apply_confirmed_corrections([item],[self.correction]),([],[item['id']]))
                self.assertEqual(item,before)
        for change in ({'translation_evidence':None},{'reviewed_ai_announcement':{'substantive':'yes'}}):
            item=copy.deepcopy(self.original);before=copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item],[{**self.correction,**change}]),([],[item['id']]))
            self.assertEqual(item,before)

    def test_incidental_sector_list_remains_excluded_and_all_citations_are_literal(self):
        fixes=json.loads((ROOT/'data/government_corrections.json').read_text())
        for ident in ('e35232e902a0bcc3e9d1','73044f0a81614d06309c','abc90cdb4fb8638c00de'):
            fix=next(x for x in fixes if x['id']==ident)
            self.assertTrue(collector.source_contains_quotes(fix['translation_evidence']['english_translation'],fix))
        fix=next(x for x in fixes if x['id']=='abc90cdb4fb8638c00de')
        result=collector.validate_ai_announcement_output(fix['translation_evidence']['english_translation'],fix['reviewed_ai_announcement'])
        self.assertEqual(result,{'status':'excluded','reason':'incidental_ai_reference'})
        self.assertEqual(fix['roles'][1]['entity_code'],'DOM')
        self.assertNotIn('sovereignty_borders',fix['topics'])
