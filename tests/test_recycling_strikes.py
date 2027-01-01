import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class RecyclingStrikes(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_recycling_strikes.json').read_text()).items():
            step = next(c for c in cs if c['id'] == ident)
            body = step['reviewed_source_text']

            for public in ((True,) if ident == 'aec740c964393c8ae4f6' else (False, True)):
                row = copy.deepcopy(original)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [step], public=public), ([ident], []))
                    self.assertTrue(source_contains_quotes(body, row))
                    self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                    self.assertLessEqual(len(row['ticker_message'].split()), 16)
                    for part in [row, *row['roles'], *row['viewpoints']]:
                        self.assertIn(part['evidence_quote'], body)
                if ident == 'aec740c964393c8ae4f6':
                    self.assertEqual(row['topics'], ['technology_supply_chains', 'water',
                                                       'civil_protection', 'climate_environment'])
                    self.assertEqual(row['secondary_narratives'], row['topics'][1:])
                    self.assertIn('requires Commerce to develop', row['ticker_message'])
                    self.assertNotIn('topic_evidence', row)
                    self.assertNotIn('recovered_topic_evidence', row)
                elif ident == 'eb04eebf81fed0c2d03e':
                    self.assertEqual([x['role'] for x in row['roles']], ['projecting_power'])
                    self.assertIn('Jeff Merkley', row['viewpoints'][1]['evidence_quote'])
                    for key in ('ticker_message', 'english_summary', 'short_rationale'):
                        self.assertIn('White House', row[key])
                        self.assertNotRegex(row[key], 'strikes (on|against)')
                else:
                    self.assertEqual(row['topics'], original['topics'])
                for change in (dict(human_reviewed=True), dict(source_text_sha256='different'),
                               dict(evidence_quote='reviewed later')):
                    altered = dict(original, **change)
                    before = copy.deepcopy(altered)
                    self.assertFalse(apply_confirmed_corrections([altered], [step])[0])
                    self.assertEqual(altered, before)

    def test_auto_defence_label_already_present(self):
        import audit_government_sources as audit
        item, issue = json.loads(Path(__file__).with_name('fixture_auto_industry.json').read_text())
        self.assertIn('military_defence', item['topics'])
        self.assertEqual(item['ai_announcement']['status'], 'excluded')
        self.assertTrue(audit.source_reviewed_nonfinding(item, issue))
        for change in (dict(topics=[]), dict(url='different')):
            self.assertFalse(audit.source_reviewed_nonfinding(dict(item, **change), issue))
        self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, evidence='different')))
        self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, explanation='new')))
