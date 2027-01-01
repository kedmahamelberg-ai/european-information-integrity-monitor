import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes, literal_publisher_english
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class BayParty(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_bay_party.json').read_text()).items():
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
                self.assertEqual(row['topics'], original['topics'])
                self.assertEqual(row['roles'], original['roles'])
                self.assertEqual(row["english_summary"], original["english_summary"])
                self.assertEqual(row["published_date"], original["published_date"])
                for change in (dict(human_reviewed=True), dict(source_text_sha256="changed"),
                               dict(evidence_quote="changed")):
                    held = dict(original, **change)
                    self.assertFalse(apply_confirmed_corrections([held], [step])[0])

    def test_household_support(self):
        items = json.loads((Path(__file__).parents[1] / 'data/government_reviewed_inputs.json').read_text())
        record, = [x for x in items if x['id'] == 'a383aae7e6b31d22c4ab']
        self.assertLessEqual(len(record['summary'].split()), 45)
        for condition in ['England outside London', 'six months', 'bands A to D']:
            self.assertIn(condition, record['summary'])

    def test_exact_allegations(self):
        import audit_government_sources as audit
        for item, issues in json.loads(Path(__file__).with_name("fixture_sport_peace.json").read_text()):
            for issue in issues:
                self.assertTrue(audit.source_reviewed_nonfinding(item, issue))
                self.assertFalse(audit.source_reviewed_nonfinding(dict(item, topics=["different"]), issue))
                self.assertFalse(audit.source_reviewed_nonfinding(dict(item, url="changed"), issue))
                self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, evidence="changed")))
                self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, explanation="changed")))
