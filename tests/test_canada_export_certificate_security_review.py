"""An export-document upgrade must not inherit a food-security label."""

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


class CanadaExportCertificateReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = json.loads((ROOT / 'data/government_corrections.d/'
                                 '2026-12-10-canada-electronic-export-certification.json').read_text())[0]

    def item(self):
        return {
            'id': self.review['id'], 'url': self.review['source_url'],
            'title': 'Canada launches electronic export certificates for plant and plant products to Brazil and the Philippines, supporting over $480 million in trade',
            'published_at': '2026-12-09T05:00:00+00:00',
            'source_text_chars': 2998, 'translated_text_chars': 2998,
            'source_text_sha256': self.review['source_text_sha256'],
            'classification_status': 'provisional', 'human_reviewed': False,
            'relevance': 'related', 'topics': ['food_security'],
            'english_summary': 'On December 9, 2026, the Canadian Food Inspection Agency began issuing electronic phytosanitary certificates for plant exports to Brazil and the Philippines, replacing paper processes to reduce errors, delays, and costs. The service supports over $480 million in annual trade.',
            'ticker_message': 'Canada introduces electronic plant export certificates for Brazil and the Philippines, including checks for regulated pests.',
            'topic_evidence': {'food_security': 'Existing certificates check for pests.'},
            'roles': [], 'viewpoints': [{'speaker': 'Canadian Food Inspection Agency'}],
            'ai_announcement': {'status': 'excluded', 'reason': 'no_explicit_ai_reference'},
        }

    def test_exact_source_review_changes_only_security_interpretation(self):
        item = self.item()
        source = self.review['reviewed_source_text']
        self.assertEqual(len(source), 2998)
        self.assertEqual(hashlib.sha256(source.encode()).hexdigest(),
                         self.review['reviewed_source_sha256'])
        self.assertEqual(source_evidence_fingerprint(item),
                         self.review['source_evidence_fingerprint'])
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                         ([item['id']], []))
        self.assertEqual(item['topics'], [])
        self.assertEqual(item['relevance'], 'not_related')
        self.assertEqual(item['topic_evidence'], {})
        self.assertEqual(item['viewpoints'], [])
        self.assertTrue(item['source_reviewed'])
        self.assertFalse(item['human_reviewed'])
        for field in ('published_at', 'english_summary', 'ticker_message',
                      'ai_announcement', 'source_text_sha256'):
            self.assertEqual(item[field], before[field], field)
        once = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                         ([item['id']], []))
        self.assertEqual(item, once)

    def test_changed_source_or_signed_review_holds(self):
        for field, value in [
            ('human_reviewed', True), ('title', 'Revised publisher headline'),
            ('source_text_sha256', '0' * 64),
            ('classification_status', 'needs_review'),
            ('topics', ['technology_supply_chains']),
        ]:
            item = self.item()
            item[field] = value
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                             ([], [item['id']]), field)
            self.assertEqual(item, before, field)

    def test_classifier_and_topic_review_receive_export_document_guard(self):
        for kwargs in ({}, {'topic_review': True}):
            with self.subTest(kwargs=kwargs), patch.dict(os.environ, OPENAI_API_KEY='test'), patch.object(
                    collector.urllib.request, 'urlopen', side_effect=RuntimeError('capture')) as request:
                with self.assertRaisesRegex(RuntimeError, 'capture'):
                    collector.ask_openai('Electronic export certificates.', **kwargs)
                payload = json.loads(request.call_args.args[0].data)
                self.assertIn('Digitizing an existing export certificate',
                              payload['input'][0]['content'])


if __name__ == '__main__':
    unittest.main()
