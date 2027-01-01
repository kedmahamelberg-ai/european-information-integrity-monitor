import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class EmergencyAPEC(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_emergency_apec.json').read_text()).items():
            step = next(c for c in cs if c['id'] == ident)
            body = step['reviewed_source_text']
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
                if ident == 'd03173faab0fb75bf631':
                    self.assertEqual(row['topics'], ['food_security'])
                    self.assertIn('formulated guiding principles', row['evidence_quote'])
                    self.assertTrue(row['related'])
                    self.assertEqual(apply_confirmed_corrections([dict(original, topics=['other'])], [step]), ([], [ident]))
                elif ident == 'd2c4c968d93537053596':
                    self.assertEqual(row['topics'], ['energy', 'technology_supply_chains'])
                    self.assertEqual(row['secondary_narratives'], ['technology_supply_chains'])
                    self.assertIn('depends on', row['short_rationale'])
                    self.assertEqual(apply_confirmed_corrections([dict(original, ticker_message='later')], [step]), ([], [ident]))
                elif ident == 'd4f4edb85306eefb6d35':
                    self.assertFalse(row['related'])
                    self.assertEqual(row['topics'], [])
                    self.assertEqual(row['primary_narrative'], 'none_unclear')
                    self.assertIn('extend the suspension', row['english_summary'])
                    self.assertLessEqual(len(row['english_summary'].split()), 45)
                    self.assertFalse(apply_confirmed_corrections([dict(original, topics=['other'])], [step])[0])
                else:
                    self.assertEqual(row['topics'], original['topics'])
                for change in (dict(human_reviewed=True), dict(source_text_sha256='different'),
                               dict(evidence_quote='reviewed later')):
                    altered = dict(original, **change)
                    before = copy.deepcopy(altered)
                    self.assertFalse(apply_confirmed_corrections([altered], [step])[0])
                    self.assertEqual(altered, before)

    def test_growth_vision_does_not_change_food_security_or_civilian_ai(self):
        import audit_government_sources as audit
        item, issue = json.loads(Path(__file__).with_name('fixture_apec_growth.json').read_text())
        self.assertEqual(item['topics'], ['food_security'])
        self.assertEqual(item['ai_announcement']['status'], 'included')
        self.assertTrue(audit.source_reviewed_nonfinding(item, issue))
        for change in (dict(source_text_sha256='different'), dict(topics=[]), dict(url='different')):
            self.assertFalse(audit.source_reviewed_nonfinding(dict(item, **change), issue))
        self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, evidence='different')))
        self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, explanation='new')))
