import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import ai_context_only, fused_copy_artifacts, unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections
from collect_government_news import validate_ai_announcement_output, ModelOutputError

ROWS = json.loads((ROOT / 'data/government_corrections.d/2026-12-18-short-tails.json').read_text())


class TestTickerCompletion(unittest.TestCase):
    def test_followup_tickers_are_complete_and_source_bound(self):
        directory = ROOT / 'data/government_corrections.d'
        rows = json.loads((directory / '2026-12-18-ticker-followup.json').read_text())
        rows += [row for row in json.loads((directory / '2026-12-12-copy-cohort-summary.json').read_text())
                 if row['id'] == 'cd36ebc6f9bdc6322dd5']
        self.assertEqual(len(rows), 13)
        for row in rows:
            with self.subTest(item=row['id']):
                original = row['copy_before']['ticker_message']
                for check in (fused_copy_artifacts, unsupported_copy_artifacts):
                    self.assertTrue(check('', {'ticker_message': original}))
                    self.assertFalse(check('', {field: row[field] for field in row['review_scope']}))
                self.assertLessEqual(len(row['ticker_message'].split()), 18)
                self.assertTrue(row['ticker_message'].endswith('.'))
                if row['id'] == '085b85b2ffba7a85c96b':
                    self.assertIn('would next present', row['english_summary'])
                    self.assertLessEqual(len(row['english_summary'].split()), 45)

    def test_fragment_at_limit(self):
        for check in (fused_copy_artifacts, unsupported_copy_artifacts):
            for row in ROWS:
                self.assertTrue(check('of the and', row['copy_before']), row['id'])
                self.assertFalse(check('', {'ticker_message': row['ticker_message']}))
            self.assertFalse(check('', {'ticker_message': 'word ' * 17 + 'information.'}))

    def test_division_is_not_a_method(self):
        q = next(r['division_only']['before']['evidence_quote'] for r in ROWS if 'division_only' in r)
        with self.assertRaisesRegex(ModelOutputError, 'ai_announcement_only_context'):
            validate_ai_announcement_output(q, dict(substantive=True, evidence_quote=q,
                                             headline='Data/AI Division', summary=q))
        self.assertTrue(ai_context_only('Collaboration entre l’IMSEE et la Division Data / IA.'))
        self.assertFalse(ai_context_only('IMSEE worked with the Data/AI Division to deploy an AI model.'))

    def test_translated_seed_and_owner_protected(self):
        row = next(r for r in ROWS if 'division_only' in r)
        proof = row['division_only']
        item = dict(row['reviewed_identity'], id=row['id'], topics=[], classification_status='provisional',
                    ai_announcement=proof['before'], ai_announcement_attempt=dict(status='completed',
                    source_sha256=proof['attempt_sha256']), **row['copy_before'])
        for delta in [dict(human_reviewed=True), dict(source_revision_pending=True), dict(topics=['other_security']),
                      dict(ai_announcement_attempt=dict(status='completed', source_sha256='0'*64))]:
            held = dict(item, **delta)
            self.assertEqual(apply_confirmed_corrections([held], [row]), ([], [row['id']]))
            self.assertEqual(held, dict(item, **delta))
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([item], [row]), ([row['id']], []))
            self.assertEqual(item['ai_announcement']['status'], 'excluded')
            self.assertEqual(item['ticker_message'], row['ticker_message'])

class ShortConjunctionTests(unittest.TestCase):
    def test_sweden_last_word_and_source_exceptions(self):
        row = json.loads((ROOT / 'data/government_corrections.d/2026-12-19-sweden-ticker.json').read_text())[0]
        for check in (fused_copy_artifacts, unsupported_copy_artifacts):
            self.assertTrue(check('', row['copy_before']))
            self.assertFalse(check('', {'ticker_message':row['ticker_message']}))
            self.assertFalse(check('The name is andsecurity.', row['copy_before']))
        self.assertTrue(unsupported_copy_artifacts('trade and defence', {'ticker_message':'trade anddefence'}))
        self.assertFalse(unsupported_copy_artifacts('trade and defence', {'ticker_message':'Android devices'}))
