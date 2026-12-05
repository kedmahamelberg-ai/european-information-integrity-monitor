import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as collector
import audit_government_sources as audit
from government_copy_contract import SOURCE_EVIDENCE_GUIDANCE
from government_topic_contract import TOPIC_QUALIFICATION_GUIDANCE
from government_reviews import apply_confirmed_corrections


class SharedPromptAndEnglishEvidenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.corrections = {row['id']: row for row in json.loads(
            (ROOT / 'data/government_corrections.json').read_text())}
        cls.uk = cls.corrections['33ae6edef2e6a5d81e81']
        cls.source = cls.uk['translation_evidence']['english_translation']

    def capture_request(self, call):
        with patch.dict('os.environ', {'OPENAI_API_KEY': 'unit-test-no-network'}), patch(
                'urllib.request.urlopen', side_effect=RuntimeError('captured')) as http:
            with self.assertRaises(RuntimeError):
                call()
        self.assertEqual(http.call_count, 1)
        return json.loads(http.call_args.args[0].data)

    def test_shared_rules_reach_every_existing_classification_stage(self):
        for kwargs in ({}, {'classification': False, 'topic_review': True},
                       {'classification': False, 'topic_candidates': {'nuclear_cbrn': self.source}},
                       {'classification': False, 'ai_review': True}):
            with self.subTest(kwargs=kwargs):
                request = self.capture_request(lambda: collector.ask_openai(self.source, **kwargs))
                payload = json.dumps(request, ensure_ascii=False)
                self.assertIn(TOPIC_QUALIFICATION_GUIDANCE, payload)
                self.assertIn(SOURCE_EVIDENCE_GUIDANCE, payload)

    def test_translation_and_summary_keep_source_evidence_rules(self):
        for kwargs in ({'classification': False}, {'classification': False, 'summary_only': True}):
            request = self.capture_request(lambda: collector.ask_openai(self.source, **kwargs))
            self.assertIn(SOURCE_EVIDENCE_GUIDANCE, json.dumps(request, ensure_ascii=False))

    def test_independent_audit_receives_same_policy_and_complete_original(self):
        request = self.capture_request(lambda: audit.audit_model(self.source, {**self.uk, 'url': self.uk['source_url']}))
        self.assertIn(TOPIC_QUALIFICATION_GUIDANCE, request['input'][0]['content'])
        self.assertIn(SOURCE_EVIDENCE_GUIDANCE, request['input'][0]['content'])
        self.assertIn('equivalent unquoted prose', request['input'][0]['content'])
        self.assertEqual(json.loads(request['input'][1]['content'])['full_official_article'], self.source)

    def read_uk(self, article_language='', document_language='en-GB'):
        item = {'country_code': 'GB', 'url': self.uk['source_url']}
        markup = f'<html lang="{document_language}"><div class="govspeak" {article_language}><p>{self.source}</p></div></html>'
        with patch.object(collector, 'fetch', return_value=(item['url'], markup.encode())):
            text = collector.article_text(item)
        self.assertEqual(text, self.source)
        return item

    def test_English_article_is_literal_but_Welsh_overrides_navigation_language(self):
        item = self.read_uk()
        self.assertEqual(item['source_language'], 'en')
        self.assertTrue(collector.is_english_government_source(item))
        welsh = self.read_uk('lang="cy"')
        self.assertEqual(welsh['source_language'], 'cy')
        self.assertFalse(collector.is_english_government_source(welsh))
        missing = self.read_uk(document_language='')
        self.assertFalse(collector.is_english_government_source(missing))

    def test_deterministic_audit_catches_paraphrases_even_when_model_finds_nothing(self):
        item = {**copy.deepcopy(self.uk), 'country_code': 'GB', 'url': self.uk['source_url']}
        markup = f'<html lang="en"><div class="govspeak"><p>{self.source}</p></div></html>'
        with patch.object(collector, 'fetch', return_value=(item['url'], markup.encode())), patch.object(
                audit, 'audit_model', return_value=[]):
            self.assertEqual(audit.audit_one(item), [])
            item['evidence_quote'] = 'An invented paraphrase.'
            item['roles'][0]['evidence_quote'] = 'A rewritten role quotation.'
            item['viewpoints'][0]['evidence_quote'] = 'A rewritten viewpoint quotation.'
            issues = audit.audit_one(item)
        self.assertEqual({issue['field'] for issue in issues}, {'evidence_quote', 'roles', 'viewpoints'})

    def test_source_bound_corrections_are_idempotent_and_preserve_signed_reviews(self):
        identities = {
            '1027d517d8ff4b56f2f1': ("Stéphanie Obertin à Bruxelles et à Munich: renforcer la coopération européenne en matière de recherche et d'innovation", '2026-12-04T14:38:34+00:00', 2902, 2517),
            '33ae6edef2e6a5d81e81': ('A joint statement from Downing Street and the Élysée Palace: 4 December 2026', '2026-12-04T16:03:00+00:00', 827, 846),
        }
        for ident in ('1027d517d8ff4b56f2f1', '33ae6edef2e6a5d81e81'):
            correction = self.corrections[ident]
            title, published, source_chars, translated_chars = identities[ident]
            row = dict(id=ident, url=correction['source_url'], title=title, published_at=published,
                       source_text_chars=source_chars, translated_text_chars=translated_chars)
            self.assertEqual(apply_confirmed_corrections([row], [correction], public=True), ([ident], []))
            corrected = copy.deepcopy(row)
            self.assertEqual(apply_confirmed_corrections([row], [correction], public=True), ([ident], []))
            self.assertEqual(row, corrected)
            for field in ('topic_evidence', 'recovered_topic_evidence', 'english_translation'):
                self.assertNotIn(field, row)
            # A signed owner decision must never be replaced by an agent correction.
            signed = {**row, 'human_reviewed': True}
            original = copy.deepcopy(signed)
            self.assertEqual(apply_confirmed_corrections([signed], [correction]), ([], [ident]))
            self.assertEqual(signed, original)
            drifted = {**row, 'source_text_sha256': 'changed-source'}
            self.assertEqual(apply_confirmed_corrections([drifted], [correction]), ([], [ident]))
        self.assertEqual(self.corrections['1027d517d8ff4b56f2f1']['topics'], [])
        self.assertEqual(self.uk['topics'], ['armed_conflict', 'information_influence', 'nuclear_cbrn', 'diplomacy_alliances'])
        self.assertEqual(hashlib.sha256(self.source.encode()).hexdigest(), self.uk['source_text_sha256'])
        self.assertEqual(self.uk['translated_text_chars'], 827)
        self.assertTrue(collector.source_contains_quotes(self.source, self.uk))


if __name__ == '__main__':
    unittest.main()
