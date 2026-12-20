import copy
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as c
from government_reviews import apply_confirmed_corrections


class GovernmentSummaryQuoteBounds(unittest.TestCase):
    def request_schema(self, source, **kwargs):
        with patch.dict(os.environ, OPENAI_API_KEY='test'), patch.object(
                c.urllib.request, 'urlopen', side_effect=RuntimeError('capture')) as request:
            with self.assertRaisesRegex(RuntimeError, 'capture'):
                c.ask_openai(source, False, **kwargs)
        return json.loads(request.call_args.args[0].data)

    def test_existing_summary_bound_is_enforced_during_every_copy_stage(self):
        for kwargs, field in [({'summary_only': True}, 'short_english_summary'),
                              ({}, 'short_english_summary'),
                              ({'ai_review': True}, 'short_english_summary'),
                              ({'ai_announcement': True}, 'summary')]:
            payload = self.request_schema('The agency uses artificial intelligence for public services.', **kwargs)
            self.assertEqual(payload['text']['format']['schema']['properties'][field], {'type':'string'})
            import io
            for n in (45, 46):
                output = {name:'A complete passage.' for name in payload['text']['format']['schema']['properties']}
                output[field] = ' '.join(['word'] * n) + '.'
                result = {'status':'completed','output_text':json.dumps(output)}
                with patch.dict(os.environ, OPENAI_API_KEY='test'), patch.object(
                        c.urllib.request, 'urlopen', return_value=io.BytesIO(json.dumps(result).encode())) as call:
                    if n == 45:
                        self.assertEqual(c.ask_openai('Source', False, **kwargs)[field], output[field])
                    else:
                        with self.assertRaises(c.ModelOutputError) as caught:
                            c.ask_openai('Source', False, **kwargs)
                        self.assertEqual(caught.exception.diagnostics['rejected_output'],output)
                        self.assertEqual(caught.exception.diagnostics['copy_issues'][0]['artifact'],'summary_exceeds_45_words')
                    self.assertEqual(call.call_count,1)

    def test_fused_summary_repairs_and_cached_audit(self):
        from government_copy_contract import fused_copy_artifacts, unsupported_copy_artifacts
        from government_reviews import load_confirmed_corrections
        load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        rows=json.loads((ROOT / 'data/government_corrections.d/2026-12-15-summary-boundary.json').read_text())
        self.assertEqual(len(rows),11)
        for row in rows:
            before=row['copy_before']
            self.assertTrue(fused_copy_artifacts('',before))
            self.assertTrue(unsupported_copy_artifacts('',{'short_english_summary':before['english_summary']}))
            self.assertFalse(fused_copy_artifacts(before['english_summary'],before))
            item=dict(row['reviewed_identity'], **before, id=row['id'], classification_status='provisional',
                      source_text_sha256=row['saved_source_text_sha256'],topics=['unchanged'])
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item],[row]),([row['id']],[]))
            self.assertEqual(item['topics'],['unchanged'])
            self.assertEqual(item['english_summary'],row['english_summary'])
            item['english_summary']='Edited separately.'
            self.assertEqual(apply_confirmed_corrections([item],[row]),([],[row['id']]))
        self.assertFalse(fused_copy_artifacts('',{'english_summary':'word '*44+'deinstitutionalisation.'}))

    def test_collector_copy_instructions_preserve_the_historical_audit_policy(self):
        import government_audit_backfill as backfill
        profile = json.loads((ROOT / 'config/government_source_audit_backfill.json').read_text())
        self.assertEqual(backfill.policy_hash(), profile['policy_sha256'])
        payload = self.request_schema('The government announced a project.', summary_only=True)
        prompt = payload['input'][0]['content']
        self.assertIn("do not drop an adjective's noun", prompt)
        self.assertIn('do not expand an unnamed president', prompt)

    def test_ai_quote_options_exclude_unrelated_paragraph_without_cutting_source(self):
        source = ('A solar plant has opened in the region. '
                  'A digital office uses artificial intelligence to provide government services. '
                  'Its assistant helps people complete an application.')
        payload = self.request_schema(source, ai_announcement=True)
        options = payload['text']['format']['schema']['properties']['evidence_quote']['enum']
        self.assertEqual(options, ['', 'A digital office uses artificial intelligence to provide government services.'])
        self.assertEqual(payload['input'][1]['content'], source)
        self.assertIn('not positive labels', payload['input'][0]['content'])
        self.assertEqual(c.validate_ai_announcement_output(source, {
            'substantive': False, 'evidence_quote': '', 'headline': '', 'summary': ''})['status'], 'excluded')

    def test_embedded_ai_quotes_use_full_source_without_literal_enum(self):
        passage = 'The ministry will make the "Example" learning tool available for AI training.'
        source = 'The council met on Saturday. ' + passage + ' Other AI projects were discussed.'
        payload = self.request_schema(source, ai_announcement=True)
        self.assertEqual(payload['input'][1]['content'], source)
        self.assertEqual(payload['text']['format']['schema']['properties']['evidence_quote'],
                         {'type': 'string'})
        answer = dict(substantive=True, evidence_quote=passage,
                      headline='Ministry offers AI training tool',
                      summary='The ministry will make the Example tool available for AI training.')
        self.assertEqual(c.validate_ai_announcement_output(source, answer)['evidence_quote'], passage)
        with self.assertRaisesRegex(c.ModelOutputError, 'quote_not_in_source'):
            c.validate_ai_announcement_output(source, dict(answer, evidence_quote='A fabricated AI claim.'))

    def test_native_inflections_do_not_force_empty_quotes(self):
        for source in ('Podpora umelej inteligencie v hospodárstve.',
                       'Na sjednici je donesen Nacionalni plan za razvoj umjetne inteligencije.',
                       'Täiskasvanute tehisintellektiõppeks eraldatakse raha.'):
            payload = self.request_schema(source, ai_announcement=True)
            opts = payload['text']['format']['schema']['properties']['evidence_quote']['enum']
            self.assertEqual(opts, ['', source])
        payload = self.request_schema('No recognised terms here.', ai_announcement=True)
        self.assertNotIn('enum', payload['text']['format']['schema']['properties']['evidence_quote'])
        self.assertTrue(c.unsupported_copy_artifacts('Rescue', {'ticker_message': 'Search andassist'}))

    def test_croatian_sector_praise_does_not_establish_ai_action(self):
        from government_copy_contract import ai_quote_only_middle_of_list
        self.assertTrue(ai_quote_only_middle_of_list('Pohvalio je suradnju na području gospodarstva, energetike, ulaganja, umjetne inteligencije i razvoja hrvatske industrije.'))
        self.assertFalse(ai_quote_only_middle_of_list('Vlada je donijela Nacionalni plan razvoja umjetne inteligencije.'))

    def test_long_ai_sources_keep_all_text_and_existing_literal_validation(self):
        source = ' '.join(f'Artificial intelligence is discussed in section {i}.' for i in range(250))
        payload = self.request_schema(source, ai_announcement=True)
        self.assertNotIn('enum', payload['text']['format']['schema']['properties']['evidence_quote'])
        self.assertEqual(payload['input'][1]['content'], source)
        with self.assertRaisesRegex(c.ModelOutputError, 'quote_not_in_source'):
            c.validate_ai_announcement_output(source, {'substantive': True,
                'evidence_quote': 'AI created this invented project.', 'headline': 'AI project', 'summary': 'AI project.'})

    def test_reviewed_summary_retains_the_original_pending_seed_without_a_provider_replay(self):
        source = 'The government announced new measures.'
        key = c.publisher_english_summary_key(source)
        checkpoint = {key: {'pending': True}, 'other-pin': {'pending': True}}
        summary = 'The government announced new measures.'
        with patch.object(c, 'ask_openai') as model:
            self.assertEqual(c.summarize_publisher_english(source, checkpoint, source_bound_summary=summary), summary)
            self.assertEqual(c.summarize_publisher_english(source, checkpoint, source_bound_summary=summary), summary)
        model.assert_not_called()
        self.assertEqual(checkpoint['source_bound_summary_previous'][key], {'pending': True})
        self.assertEqual(checkpoint['other-pin'], {'pending': True})
        self.assertEqual(checkpoint[key], {'short_english_summary': summary})
        item = {'translation_checkpoint': checkpoint}
        c.finish_translation_checkpoint(item)
        self.assertEqual(item['translation_checkpoint'], {
            key: {'short_english_summary': summary},
            'source_bound_summary_previous': {key: {'pending': True}}})
        ordinary = {'translation_checkpoint': {'completed': {'english_translation': source}}}
        c.finish_translation_checkpoint(ordinary)
        self.assertNotIn('translation_checkpoint', ordinary)

    def test_completed_summary_history_restores_privately_without_reclassifying(self):
        from government_reviews import source_evidence_fingerprint
        review = {'id': 'test', 'review_origin': 'source_reviewed_agent',
                  'reviewed_source_sha256': 'a' * 64, 'source_text_sha256': 'a' * 64,
                  'source_repair_only': True,
                  'summary_failure_provenance': {'source_sha256': 'a' * 64,
                      'checkpoint_key': 'b' * 64, 'error': 'publisher_english_summary_invalid_length',
                      'previous_checkpoint': {'pending': True}, 'reviewed_summary': 'Reviewed summary.'}}
        item = {'id': 'test', 'url': 'https://example.com', 'classification_status': 'provisional',
                'english_summary': 'Reviewed summary.', 'topics': ['unchanged'], 'human_reviewed': False}
        review['source_evidence_fingerprint'] = source_evidence_fingerprint(item)
        before = copy.deepcopy(item)
        apply_confirmed_corrections([item], [review])
        history = item.pop('translation_checkpoint')
        self.assertEqual(item, {**before, 'source_text_sha256': 'a' * 64})
        self.assertEqual(history['source_bound_summary_previous']['b' * 64], {'pending': True})
        public = copy.deepcopy(before)
        apply_confirmed_corrections([public], [review], public=True)
        self.assertNotIn('translation_checkpoint', public)

    def test_actual_summary_repairs_are_bound_to_source_and_not_classification_approvals(self):
        wanted = {'78a43947ff5a4560e2d7', 'c888a90516a5710be7b0', '77c4d4e3922a374fa23a'}
        overrides = {x['id']: x for x in json.loads((ROOT / 'data/government_summary_overrides.json').read_text())}
        reviews = [x for x in json.loads((ROOT / 'data/government_corrections.json').read_text()) if x['id'] in wanted and x.get('source_repair_only')]
        self.assertEqual(len(reviews), 3)
        for review in reviews:
            self.assertTrue(review['source_repair_only'])
            self.assertEqual(review['resolves_classification_error'], 'publisher_english_summary_invalid_length')
            self.assertNotIn('topics', review)
            self.assertNotIn('reviewed_ai_announcement', review)
            self.assertEqual(review['source_text_sha256'], overrides[review['id']]['source_sha256'])
            self.assertLessEqual(len(overrides[review['id']]['short_english_summary'].split()), 45)
        source = 'Complete original.'
        override = {'id': 'test', 'url': 'https://example.com',
                    'source_sha256': hashlib.sha256(source.encode()).hexdigest(),
                    'short_english_summary': 'Complete original.'}
        item = {'id': 'test', 'url': override['url']}
        self.assertEqual(c.source_bound_summary_override(item, source, {'test': override}), 'Complete original.')
        self.assertIsNone(c.source_bound_summary_override(item, source + ' Changed.', {'test': override}))

