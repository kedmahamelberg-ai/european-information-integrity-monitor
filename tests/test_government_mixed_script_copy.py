import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections


class GovernmentMixedScriptCopy(unittest.TestCase):
    def test_observed_word_corruption_is_held_without_banning_source_language_or_proper_names(self):
        value = "Officials discuss Iran’s核program,-borderを."
        self.assertTrue(unsupported_copy_artifacts('Complete English source.', {'ticker_message': value}))
        self.assertFalse(unsupported_copy_artifacts(value, {'evidence_quote': value}))
        self.assertFalse(unsupported_copy_artifacts('', {'ticker_message': 'DeepSeek (深度求索) announces a project.'}))
        self.assertFalse(unsupported_copy_artifacts('The source names ABC中文.', {'ticker_message': 'ABC中文.'}))

    def test_source_bound_ticker_patch_preserves_summary_history_and_classification(self):
        r = next(x for x in json.loads((ROOT / 'data/government_corrections.json').read_text())
                 if x['id'] == '78a43947ff5a4560e2d7')
        i = {'id': r['id'], 'url': r['source_url'],
             'title': 'Ambassador Waltz, Attorney General Blanche Take President Trump’s Winning Record to the Sunday Shows',
             'published_at': '2026-12-06T23:41:50+00:00', 'source_text_chars': 3353,
             'translated_text_chars': 3353, 'source_text_sha256': r['source_text_sha256'],
             'classification_status': 'provisional', 'human_reviewed': False,
             'english_summary': r['summary_failure_provenance']['reviewed_summary'],
             'ticker_message': r['ticker_repair_evidence']['before'],
             'topics': ['unchanged'], 'roles': [], 'viewpoints': [],
             'ai_announcement': {'status': 'excluded', 'reason': 'no_explicit_ai_reference'}}
        apply_confirmed_corrections([i], [r]);before = copy.deepcopy(i)
        self.assertEqual(i['ticker_message'], r['ticker_message'])
        self.assertTrue(unsupported_copy_artifacts('', {'ticker_message': r['ticker_repair_evidence']['before']}))
        self.assertFalse(unsupported_copy_artifacts('', {'ticker_message': r['ticker_message']}))
        self.assertEqual(i['topics'], ['unchanged'])
        self.assertNotIn('source_reviewed', i)
        self.assertIn('source_bound_summary_previous', i['translation_checkpoint'])
        self.assertEqual(apply_confirmed_corrections([i], [r]), ([i['id']], []))
        self.assertEqual(i, before)
