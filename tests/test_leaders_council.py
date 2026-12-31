import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class LeadersCouncil(unittest.TestCase):
    def test_two_separate_decisions_and_original_wording(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_leaders_council.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            row = copy.deepcopy(original)
            source = step['reviewed_source_text']
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                self.assertTrue(source_contains_quotes(source, row))
                if ident == 'b4287079579f46e5f20c':
                    self.assertFalse(row['related'])
                    self.assertEqual(row['topics'], [])
                    self.assertEqual(row['ai_announcement']['status'], 'included')
                    self.assertIn(row['ai_announcement']['evidence_quote'], source)
                    self.assertIn('data governance', row['english_summary'])
                    self.assertEqual(row['ticker_message'], original['ticker_message'])
                else:
                    self.assertFalse(source_contains_quotes(source, original))
                    self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                    self.assertEqual(row['topics'], original['topics'])
            for change in (dict(human_reviewed=True), dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([], [ident]))
                self.assertEqual(before, held)

