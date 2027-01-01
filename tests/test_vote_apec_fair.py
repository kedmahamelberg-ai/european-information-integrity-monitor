import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes, literal_publisher_english
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class VoteApecFair(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_vote_apec_fair.json').read_text()).items():
            step = next(c for c in cs if c['id'] == ident)
            body = step.get('topic_excerpt_followup', step)['reviewed_source_text']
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
                self.assertEqual(row['topics'], original['topics'])
                self.assertEqual(row['roles'], original['roles'])
                self.assertEqual(row["english_summary"], original["english_summary"])
                self.assertEqual(row["published_date"], original["published_date"])
                for change in (dict(human_reviewed=True), dict(source_text_sha256="changed"),
                               dict(evidence_quote="changed")):
                    held = dict(original, **change)
                    self.assertFalse(apply_confirmed_corrections([held], [step])[0])

    def test_prior_topic_drift_is_atomic(self):
        path = Path(__file__)
        ident = "e9e967c9f48281f93739"
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        step = next(c for c in cs if c['id'] == ident)
        row = json.loads(path.with_name('fixture_vote_apec_fair.json').read_text())[ident]
        row["topics"] = ["civil_protection"]
        before = copy.deepcopy(row)
        self.assertFalse(apply_confirmed_corrections([row], [step])[0])
        self.assertEqual(row, before)
