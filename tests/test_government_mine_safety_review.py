import copy
import hashlib
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as c
from government_reviews import apply_confirmed_corrections
import government_audit_backfill as backfill


class GovernmentMineSafetyReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = next(x for x in json.loads((ROOT / 'data/government_corrections.json').read_text())
                          if x['id'] == '3bb0b529c177ee709677')

    def item(self):
        r = self.review; prior = r['prior_copy_review']
        return {**prior['reviewed_identity'], 'id': r['id'],
                'english_summary': r['english_summary'], 'ticker_message': r['ticker_message'],
                'topics': ['critical_infrastructure', 'energy', 'water'],
                'short_rationale': 'Previous rationale.', 'relevance': 'related',
                'classification_status': 'provisional', 'human_reviewed': False,
                'source_text_sha256': r['source_text_sha256'],
                'roles': [], 'viewpoints': [], 'review_sample': False,
                'ai_announcement': {'status': 'included', 'evidence_quote': 'Existing AI source quote.'},
                'ai_announcement_attempt': {'status': 'completed', 'source_sha256': 'old-input'},
                'translation_checkpoint': {'held-input': {'pending': True}}}

    def test_scoped_source_review_adds_protection_without_replaying_or_overwriting_ai(self):
        i = self.item(); before = copy.deepcopy(i)
        with patch.object(c, 'ask_openai') as provider:
            self.assertEqual(apply_confirmed_corrections([i], [self.review]), ([i['id']], []))
        provider.assert_not_called()
        self.assertEqual(i['topics'], ['critical_infrastructure', 'energy', 'water', 'civil_protection'])
        self.assertEqual(i['secondary_narratives'], ['energy', 'water', 'civil_protection'])
        self.assertEqual(i['classification_status'], 'provisional')
        self.assertFalse(i['human_reviewed'])
        self.assertTrue(i['source_reviewed'])
        for field in ('english_summary', 'ticker_message', 'roles', 'viewpoints',
                      'ai_announcement', 'ai_announcement_attempt', 'translation_checkpoint',
                      'published_at', 'source_text_chars', 'translated_text_chars', 'review_sample'):
            self.assertEqual(i[field], before[field], field)
        once = copy.deepcopy(i)
        self.assertEqual(apply_confirmed_corrections([i], [self.review]), ([i['id']], []))
        self.assertEqual(i, once)

    def test_signed_or_changed_source_records_are_held(self):
        for field, value in [('human_reviewed', True), ('source_text_sha256', '0' * 64),
                             ('published_at', '2026-12-08T05:23:00+00:00'),
                             ('classification_status', 'needs_review'),
                             ('relevance', 'not_related'), ('topics', ['a later different decision'])]:
            i = self.item(); i[field] = value; before = copy.deepcopy(i)
            self.assertEqual(apply_confirmed_corrections([i], [self.review]), ([], [i['id']]))
            self.assertEqual(i, before)

    def test_independent_topic_prompt_does_not_change_the_pinned_audit_policy(self):
        source = 'Officials direct monitoring and accident prevention in coal mines.'
        with patch.dict(os.environ, OPENAI_API_KEY='test'), patch.object(
                c.urllib.request, 'urlopen', side_effect=RuntimeError('capture')) as request:
            with self.assertRaisesRegex(RuntimeError, 'capture'): c.ask_openai(source)
        payload = json.loads(request.call_args.args[0].data)
        prompt = payload['input'][0]['content']
        self.assertIn('prevent industrial accidents can independently support civil_protection', prompt)
        self.assertIn('equipment capacity alone does not establish that topic', prompt)
        self.assertIn('monitoring alone does not establish artificial intelligence', prompt)
        with patch.dict(os.environ, OPENAI_API_KEY='test'), patch.object(
                c.urllib.request, 'urlopen', side_effect=RuntimeError('capture')) as request:
            with self.assertRaisesRegex(RuntimeError, 'capture'): c.ask_openai(source, False, ai_review=True)
        focused_prompt = json.loads(request.call_args.args[0].data)['input'][0]['content']
        self.assertNotIn('Review protective actions independently of the headline', focused_prompt)
        profile = json.loads((ROOT / 'config/government_source_audit_backfill.json').read_text())
        self.assertEqual(backfill.policy_hash(), profile['policy_sha256'])
        self.assertEqual(self.review['prior_copy_review']['copy_only'], True)
        self.assertEqual(self.review['source_topic_review']['supported_addition'], 'civil_protection')
