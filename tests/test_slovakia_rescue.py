import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes, literal_publisher_english
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class SlovakiaRescue(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_slovakia_rescue.json').read_text()).items():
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
                if ident == "e7db014b3866aaf95f87":
                    self.assertEqual(row["topics"], ["civil_protection"])
                    self.assertEqual(row["secondary_narratives"], [])
                    self.assertEqual(row["english_summary"], original["english_summary"])
                else:
                    self.assertIn("Chinese companies", row["english_summary"])
                    self.assertEqual(row["topics"], [])
                self.assertLessEqual(len(row["english_summary"].split()), 45)
                self.assertEqual(row['roles'], original['roles'])
                self.assertEqual(row["published_date"], original["published_date"])
                for change in (dict(human_reviewed=True), dict(source_text_sha256="changed"),
                               dict(evidence_quote="changed")):
                    held = dict(original, **change)
                    self.assertFalse(apply_confirmed_corrections([held], [step])[0])
