"""Bound source-reviewed corrections to one quote or one country-code field."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as collector
from government_reviews import apply_confirmed_corrections


class MaltaSourceFieldsTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads((ROOT / 'tests/fixtures/government-malta-scoped-source-fields.json').read_text())

    def test_exact_native_source_repairs_only_one_evidence_or_identity_field(self):
        for correction in self.fixture['repairs']:
            item = copy.deepcopy(self.fixture['saved_records'][correction['id']])
            item['ai_announcement_attempt'] = {'status':'failed','source':'retained seed'}
            item['translation_checkpoint'] = {'failure':'preserved'}
            before = copy.deepcopy(item)
            field = correction['review_scope'][0]
            self.assertEqual(apply_confirmed_corrections([item], [correction]), ([item['id']], []))
            self.assertEqual(item, {**before, field:correction[field],
                                    'source_text_sha256':correction['source_text_sha256']})
            self.assertNotIn('source_reviewed',item)
            self.assertEqual(apply_confirmed_corrections([item], [correction]), ([item['id']], []))

    def test_stale_source_signed_or_changed_record_does_not_apply(self):
        for correction in self.fixture['repairs']:
            for change in [{'human_reviewed':True},{'source_text_sha256':'f'*64},
                           {correction['review_scope'][0]:[]}]:
                item={**copy.deepcopy(self.fixture['saved_records'][correction['id']]),**change}
                before=copy.deepcopy(item)
                self.assertEqual(apply_confirmed_corrections([item],[correction]),([],[item['id']]))
                self.assertEqual(item,before)

    def test_scope_cannot_rewrite_meaning_or_invent_a_literal_quote(self):
        for original in self.fixture['repairs']:
            field=original['review_scope'][0]
            bad=copy.deepcopy(original)
            bad[field][0]['summary' if field=='viewpoints' else 'rationale']='A changed factual proposition.'
            item=copy.deepcopy(self.fixture['saved_records'][original['id']])
            before=copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item],[bad]),([],[item['id']]))
            self.assertEqual(item,before)
            bad=copy.deepcopy(original)
            if field=='viewpoints':bad[field][2]['evidence_quote']='An invented statement absent from the source.'
            else:bad[field][1]['entity_code']='MLT'
            self.assertEqual(apply_confirmed_corrections([item],[bad]),([],[item['id']]))
            self.assertEqual(item,before)

    def test_existing_country_guard_and_collector_passage_instructions_cover_observed_cases(self):
        correction=next(c for c in self.fixture['repairs'] if c['review_scope']==['roles'])
        self.assertFalse(collector.role_country_codes_match({'roles':correction['roles_before']}))
        self.assertTrue(collector.role_country_codes_match({'roles':correction['roles']}))
        from test_government_topic_contract import TopicContractTests
        fixture=TopicContractTests();answer=fixture.classification_answer()
        with patch.dict(collector.os.environ,OPENAI_API_KEY='test'),fixture.call_classifier(answer) as request:
            collector.ask_openai('The policy addresses AI misuse and water protection.')
        text=json.loads(request.call_args.args[0].data)['input'][0]['content']
        self.assertIn("speaker's own proposition",text)
        self.assertIn('previous speaker',text)
        self.assertIn('never generate or shorten its quotation',text)

    def test_exact_native_quoted_sentence_boundary_keeps_the_next_speaker_complete(self):
        correction=next(c for c in self.fixture['repairs'] if c['review_scope']==['viewpoints'])
        source=correction['reviewed_source_text']
        passages=list(collector.topic_source_passages(source).values())
        author=next(p for p in passages if p.startswith('Nittama li dan il-ktieb'))
        designer=next(p for p in passages if p.startswith('Matthew Azzopardi,'))
        self.assertNotIn('Matthew Azzopardi',author)
        self.assertTrue(author.endswith('pajjiżna.”'))
        self.assertIn(correction['viewpoints'][2]['evidence_quote'],designer)
        self.assertTrue(designer.endswith('Mario Baldacchino.”'))
        self.assertEqual(' '.join(passages),' '.join(source.split()))
        for closing in ['”','"',"’","'"]:
            text='The author stated a complete proposition.'+closing+' The designer stated another complete proposition.'
            self.assertEqual(len(collector.topic_source_passages(text)),2)


if __name__ == '__main__':
    unittest.main()
