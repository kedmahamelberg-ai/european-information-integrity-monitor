import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as c
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class GovernmentAISourceVerdict(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = next(x for x in json.loads((ROOT / 'data/government_corrections.json').read_text())
                          if x['id'] == 'bcc90ac529236339ad7e')

    def item(self):
        r = self.review
        return {'id': r['id'], 'url': r['source_url'],
                'title': 'Жаңа өндіріс, күн электр стансасы және спорт кешендері: Қазақстан өңірлерінде қандай нысандар іске қосылды',
                'published_at': '2026-12-07T03:00:00+00:00',
                'source_text_chars': 2268, 'translated_text_chars': 2320,
                'classification_status': 'provisional', 'human_reviewed': False,
                'topics': ['unchanged_topic'], 'roles': [], 'viewpoints': [],
                'english_summary': 'Existing summary.', 'ticker_message': 'Existing ticker.',
                'translation_checkpoint': {'held-input': {'pending': True}},
                'ai_announcement': copy.deepcopy(r['ai_announcement_before']),
                'ai_announcement_attempt': {'status': 'failed', 'error_type': 'ModelOutputError',
                    'error': 'ai_announcement_quote_lacks_ai', 'validation_note': 'ai_announcement_quote_lacks_ai',
                    'request_number': 2, 'source_sha256': r['translation_evidence']['translation_sha256'],
                    'source': r['translation_evidence']['english_translation']}}

    def test_exact_independent_verdict_keeps_failed_seed_and_every_other_decision(self):
        item = self.item(); before = copy.deepcopy(item)
        self.assertEqual(source_evidence_fingerprint(item), self.review['source_evidence_fingerprint'])
        with patch.object(c, 'ask_openai') as provider:
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([item['id']], []))
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([item['id']], []))
        provider.assert_not_called()
        for key in before:
            if key != 'ai_announcement': self.assertEqual(item[key], before[key], key)
        self.assertTrue(c.ai_model_review_held(item))
        self.assertFalse(c.ai_announcement_unattempted(item))
        self.assertEqual(item['ai_announcement']['status'], 'included')
        self.assertNotIn('source_reviewed', item)
        self.assertEqual(item['ai_announcement_source_reviewed_sha256'], self.review['translation_evidence']['translation_sha256'])

    def test_public_materialization_removes_private_seed_and_is_idempotent(self):
        item = self.item()
        self.assertEqual(apply_confirmed_corrections([item], [self.review], public=True), ([item['id']], []))
        self.assertNotIn('ai_announcement_attempt', item)
        self.assertNotIn('translation_checkpoint', item)
        self.assertNotIn('english_translation', item)
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review], public=True), ([item['id']], []))
        self.assertEqual(item, before)

    def test_missing_or_changed_failed_pin_cannot_be_released(self):
        for field, value in [('status', 'started'), ('error', 'different_failure'),
                             ('source', 'changed source'), ('request_number', 1), ('source_sha256', '0' * 64)]:
            item = self.item(); item['ai_announcement_attempt'][field] = value
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([], [item['id']]))
            self.assertEqual(item, before)
        item = self.item(); item.pop('ai_announcement_attempt')
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([], [item['id']]))
        self.assertEqual(item, before)

    def test_signed_completed_or_newer_source_decisions_remain_protected(self):
        for field, value in [('human_reviewed', True), ('source_text_sha256', '0' * 64),
                             ('url', 'https://example.com/new'),
                             ('ai_announcement', {'status': 'excluded', 'reason': 'not_substantive_ai'})]:
            item = self.item(); item[field] = value; before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([], [item['id']]))
            self.assertEqual(item, before)

    def test_review_cannot_smuggle_other_labels_or_nonliteral_evidence(self):
        for mutate in [lambda r: r.update(topics=[]),
                       lambda r: r['reviewed_ai_announcement'].update(evidence_quote='AI opened an invented office.'),
                       lambda r: r['translation_evidence'].update(english_translation='changed'),
                       lambda r: r.update(ai_announcement_only='true'),
                       lambda r: r['resolves_ai_quote_failure'].update(error='different_failure')]:
            review = copy.deepcopy(self.review); mutate(review)
            item = self.item(); before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [item['id']]))
            self.assertEqual(item, before)

    def test_post_review_changed_failed_pin_still_holds(self):
        item = self.item(); apply_confirmed_corrections([item], [self.review])
        item['ai_announcement_attempt']['source'] = 'A different failed request.'
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([], [item['id']]))
        self.assertEqual(item, before)

