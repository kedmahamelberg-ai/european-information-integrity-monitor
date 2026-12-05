import copy
import http.client
import json
from pathlib import Path
import sys
import unittest
import urllib.error
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as collector
from government_reviews import apply_confirmed_corrections

class SourceTransportAndEnglishTests(unittest.TestCase):
    def test_partial_read_is_discarded_and_exact_get_is_retried(self):
        url = 'https://www.governo.it/it/notizie-chigi'
        full = (url, b'<html>complete official archive</html>')
        with patch.object(collector, '_fetch_once', side_effect=[http.client.IncompleteRead(b'partial'), full]) as read, patch.object(collector.time, 'sleep'):
            self.assertEqual(collector.fetch(url, limit=123456, timeout=20), full)
        self.assertEqual(read.call_count, 2)
        self.assertEqual(read.call_args_list[0], read.call_args_list[1])

    def test_persistent_partial_read_remains_unverified_after_three_attempts(self):
        with patch.object(collector, '_fetch_once', side_effect=http.client.IncompleteRead(b'partial')) as read, patch.object(collector.time, 'sleep'):
            with self.assertRaises(http.client.IncompleteRead):
                collector.fetch('https://www.governo.it/it/notizie-chigi')
        self.assertEqual(read.call_count, 3)
        self.assertEqual(collector.source_failure_diagnostic(http.client.IncompleteRead(b'partial'))['error_category'], 'incomplete_response')

    def test_access_denial_is_not_a_partial_response_retry(self):
        error = urllib.error.HTTPError('https://example.gov/', 403, 'denied', {}, None)
        with patch.object(collector, '_fetch_once', side_effect=error) as read:
            with self.assertRaises(urllib.error.HTTPError):
                collector.fetch('https://example.gov/')
        self.assertEqual(read.call_count, 1)

    def test_only_explicit_publisher_English_variants_keep_original_wording(self):
        for country, url, expected in [
            ('AM', 'https://www.primeminister.am/en/press-release/item/2026/12/04/Nikol-Pashinyan-online-course/', True),
            ('AM', 'https://www.primeminister.am/hy/press-release/item/2026/12/04/example/', False),
            ('AM', 'https://example.org/en/press-release/item/2026/12/04/example/', False),
            ('MT', 'https://departmentofinformation.gov.mt/press-release/2026/pr262103en', True),
            ('MT', 'https://departmentofinformation.gov.mt/press-release/2026/pr262103', False),
        ]:
            with self.subTest(url=url):
                self.assertEqual(bool(collector.is_english_government_source({'country_code': country, 'url': url})), expected)

    def test_armenian_correction_uses_literal_original_quotes_without_changing_AI_copy(self):
        corrections = json.loads((ROOT / 'data/government_corrections.json').read_text())
        correction = next(c for c in corrections if c['id'] == '7e1004058fd363c66a72')
        source = correction['translation_evidence']['english_translation']
        self.assertEqual(len(source), 987)
        self.assertTrue(collector.source_contains_quotes(source, correction))
        for quote in [correction['ai_topic_evidence_quote'], *correction['recovered_topic_evidence'].values()]:
            self.assertIn(quote, source)
        row = dict(id=correction['id'], url=correction['source_url'], title='Led by the Prime Minister, heads of a number of state bodies participate in Oxford University program on artificial intelligence', published_at='2026-12-03T20:00:00+00:00', source_text_chars=987, translated_text_chars=961, topics=['artificial_intelligence'])
        self.assertEqual(apply_confirmed_corrections([row], [correction]), ([row['id']], []))
        self.assertFalse(row['human_reviewed'])
        self.assertEqual(row['topics'], ['artificial_intelligence'])
        self.assertEqual(row['english_summary'], correction['english_summary'])
        self.assertEqual(row['ai_topic_evidence_quote'], correction['ai_topic_evidence_quote'])
        self.assertEqual(row['translated_text_chars'], 987)
        original = {**row, 'human_reviewed': True}
        signed = copy.deepcopy(original)
        self.assertEqual(apply_confirmed_corrections([signed], [correction]), ([], [signed['id']]))
        self.assertEqual(signed, original)

    def test_public_correction_cleans_existing_internal_fields_and_does_not_restore_them(self):
        corrections = json.loads((ROOT / 'data/government_corrections.json').read_text())
        correction = next(c for c in corrections if c['id'] == '7e1004058fd363c66a72')
        row = dict(id=correction['id'], url=correction['source_url'], title='Led by the Prime Minister, heads of a number of state bodies participate in Oxford University program on artificial intelligence', published_at='2026-12-03T20:00:00+00:00', source_text_chars=987, translated_text_chars=961, topics=['artificial_intelligence'], topic_evidence={'old': 'internal'}, recovered_topic_evidence={'old': 'internal'}, english_translation='private retained input', classification_diagnostics={'private': 'model output'})
        private = copy.deepcopy(row)
        public = copy.deepcopy(row)
        apply_confirmed_corrections([private], [correction])
        self.assertIn('topic_evidence', private)
        self.assertEqual(private['english_translation'], correction['translation_evidence']['english_translation'])
        apply_confirmed_corrections([public], [correction], public=True)
        self.assertEqual(public['topics'], ['artificial_intelligence'])
        self.assertEqual(public['english_summary'], correction['english_summary'])
        self.assertIn(correction['ai_topic_evidence_quote'], correction['translation_evidence']['english_translation'])
        for field in ('topic_evidence', 'recovered_topic_evidence', 'english_translation', 'classification_diagnostics'):
            self.assertNotIn(field, public)
        unrelated = dict(id='uncorrected', topic_evidence={'old':'internal'})
        apply_confirmed_corrections([unrelated], [], public=True)
        self.assertNotIn('topic_evidence', unrelated)

if __name__ == '__main__':
    unittest.main()
