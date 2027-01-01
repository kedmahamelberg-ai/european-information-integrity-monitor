import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes, literal_publisher_english
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class ProtocolTravel(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_protocol_travel.json').read_text()).items():
            step = next(c for c in cs if c['id'] == ident)
            body = step['reviewed_source_text']
            self.assertEqual(literal_publisher_english(original, body), body)
            self.assertFalse(source_contains_quotes(body, original))
            for public in (False, True):
                row = copy.deepcopy(original)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [step], public=public), ([ident], []))
                    self.assertTrue(source_contains_quotes(body, row))
                    self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                    self.assertLessEqual(len(row['ticker_message'].split()), 16)
                    for part in [row, *row['roles'], *row['viewpoints']]:
                        self.assertIn(part['evidence_quote'], body)
                self.assertFalse(row['related'])
                self.assertEqual(row['topics'], [])
                self.assertEqual(row['secondary_narratives'], [])
                self.assertEqual(row['primary_narrative'], 'none_unclear')
                self.assertEqual(row['relevance'], 'not_related')
                if 'speaker_copy_before' in step:
                    self.assertIn('sign a protocol', row['ticker_message'])
                    self.assertIn('pending domestic approval', row['ticker_message'])
                    changed = dict(original, ticker_message='later edit')
                    self.assertEqual(apply_confirmed_corrections([changed], [step]), ([], [ident]))
