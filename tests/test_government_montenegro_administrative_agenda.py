"""The October cabinet list is an administrative notice, not three security acts."""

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
import collect_government_news as collector
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class MontenegroAdministrativeAgendaReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = json.loads((ROOT / 'data/government_corrections.d/'
                                 '2026-12-10-montenegro-administrative-agenda.json').read_text())[0]

    def item(self):
        return {
            'id': self.review['id'], 'url': self.review['source_url'],
            'title': 'Saopštenje o odlukama Vlade Crne Gore donijetim na telefonskoj sjednici održanoj 14. oktobra 2026. godine',
            'published_at': '2026-10-15T22:00:00+00:00',
            'source_text_chars': 2576, 'translated_text_chars': 2793,
            'classification_status': 'provisional', 'human_reviewed': False,
            'relevance': 'related',
            'topics': ['critical_infrastructure', 'sovereignty_borders', 'civil_protection'],
            'english_summary': 'On October 14, 2026, the Government decided on amendments to foreigner laws, locations and funding for cultural and infrastructure projects, urban planning approvals including border crossings and ski center water supply, and staffing changes in the Ministry of Public Administration.',
            'roles': [], 'viewpoints': [{'speaker': 'Government of Montenegro',
                                        'summary': 'Unverified security inference'}],
            'ai_announcement': {'status': 'excluded', 'reason': 'no_ai_in_saved_monitor_record'},
            'review_sample': False,
        }

    def test_scoped_source_review_is_idempotent_and_preserves_ai_and_review_history(self):
        item = self.item()
        self.assertEqual(source_evidence_fingerprint(item),
                         self.review['source_evidence_fingerprint'])
        source = self.review['reviewed_source_text']
        self.assertEqual(len(source), 2576)
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(),
                         self.review['reviewed_source_sha256'])
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                         ([item['id']], []))
        self.assertEqual(item['relevance'], 'not_related')
        self.assertEqual(item['topics'], [])
        self.assertEqual(item['roles'], [])
        self.assertEqual(item['viewpoints'], [])
        self.assertIn('draft amendment', item['english_summary'])
        self.assertIn('proposed technical conditions', item['ticker_message'])
        self.assertEqual(item['ai_announcement'], before['ai_announcement'])
        self.assertEqual(item['published_at'], before['published_at'])
        self.assertFalse(item['human_reviewed'])
        self.assertTrue(item['source_reviewed'])
        once = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                         ([item['id']], []))
        self.assertEqual(item, once)

    def test_changed_source_and_signed_review_cannot_be_overwritten(self):
        for field, value in [
            ('human_reviewed', True), ('title', 'Changed publisher headline'),
            ('source_text_sha256', '0' * 64),
            ('source_revision_sha256', 'f' * 64),
            ('classification_status', 'needs_review'),
            ('topics', ['a later decision']),
        ]:
            item = self.item()
            item[field] = value
            if field == 'source_revision_sha256':
                item['source_revision_pending'] = True
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                             ([], [item['id']]), field)
            self.assertEqual(item, before, field)

    def test_both_classification_prompts_reject_agenda_only_security_inference(self):
        for kwargs in ({}, {'topic_review': True}):
            with self.subTest(kwargs=kwargs), patch.dict(os.environ, OPENAI_API_KEY='test'), patch.object(
                    collector.urllib.request, 'urlopen', side_effect=RuntimeError('capture')) as request:
                with self.assertRaisesRegex(RuntimeError, 'capture'):
                    collector.ask_openai('Administrative cabinet list.', **kwargs)
                payload = json.loads(request.call_args.args[0].data)
                prompt = payload['input'][0]['content']
                self.assertIn('water system serving a ski centre', prompt)
                self.assertIn('Check each numbered item independently', prompt)
                self.assertIn('decision on a proposal', prompt)


if __name__ == '__main__':
    unittest.main()
