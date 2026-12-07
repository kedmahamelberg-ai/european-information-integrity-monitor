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
            pattern = payload['text']['format']['schema']['properties'][field]['pattern']
            self.assertIsNotNone(re.fullmatch(pattern, ' '.join(['word'] * 45)))
            self.assertIsNone(re.fullmatch(pattern, ' '.join(['word'] * 46)))
            # Empty exclusion copy is permitted by the schema; existing local
            # summary and translation validators still reject an empty result.
            self.assertIsNotNone(re.fullmatch(pattern, ''))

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

    def test_actual_summary_repairs_are_bound_to_source_and_not_classification_approvals(self):
        wanted = {'78a43947ff5a4560e2d7', 'c888a90516a5710be7b0', '77c4d4e3922a374fa23a'}
        overrides = {x['id']: x for x in json.loads((ROOT / 'data/government_summary_overrides.json').read_text())}
        reviews = [x for x in json.loads((ROOT / 'data/government_corrections.json').read_text()) if x['id'] in wanted]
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

