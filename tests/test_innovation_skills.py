import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes, literal_publisher_english
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class InnovationSkills(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_innovation_skills.json').read_text()).items():
            step = next(c for c in cs if c['id'] == ident)
            body = step['reviewed_source_text']
            self.assertEqual(literal_publisher_english(original, body), body)
            self.assertFalse(source_contains_quotes(body, original))
            for public in (False, True):
                row = copy.deepcopy(original)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [step], public=public), ([ident], []))
                    self.assertTrue(source_contains_quotes(body, row))
                    self.assertEqual(row['ai_announcement']['status'], original['ai_announcement']['status'])
                    self.assertLessEqual(len(row['ticker_message'].split()), 16)
                    for part in [row, *row['roles'], *row['viewpoints']]:
                        self.assertIn(part['evidence_quote'], body)
                if row['related']:
                    self.assertEqual(row['topics'], ['technology_supply_chains'])
                    self.assertEqual(row['primary_narrative'], 'technology_supply_chains')
                    self.assertFalse(row['secondary_narratives'])
                else:
                    self.assertIn('White paper', row['viewpoints'][0]['speaker'])
                    self.assertIn('45 countries', row['ticker_message'])
                    self.assertEqual(row['ai_announcement']['evidence_quote'], row['evidence_quote'])
                    self.assertLessEqual(len(row['english_summary'].split()), 45)
                changed = dict(original, topics=['other'])
                self.assertEqual(apply_confirmed_corrections([changed], [step]), ([], [ident]))

    def test_historical_example(self):
        import audit_government_sources as audit
        item, issue = json.loads(Path(__file__).with_name('fixture_innovation_history.json').read_text())
        self.assertEqual(item['topics'], ['technology_supply_chains'])
        self.assertEqual(item['ai_announcement']['status'], 'excluded')
        self.assertTrue(audit.source_reviewed_nonfinding(item, issue))
        for change in (dict(source_text_sha256='different'), dict(topics=[]), dict(url='different')):
            self.assertFalse(audit.source_reviewed_nonfinding(dict(item, **change), issue))
        self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, evidence='different')))
        self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, explanation='new')))
