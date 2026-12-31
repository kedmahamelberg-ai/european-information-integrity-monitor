import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes, ai_only_security_denial
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class VisitsFacility(unittest.TestCase):
    def test_two_separate_decisions_and_original_wording(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_visits_facility.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            row = copy.deepcopy(original)
            source = step['reviewed_source_text']
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                if ident == '3de11fe268505231ff8f':
                    self.assertTrue(ai_only_security_denial(original['topics'], original['short_rationale']))
                    self.assertFalse(row['related'])
                    self.assertEqual(row['topics'], [])
                    self.assertNotIn('ai_topic_evidence_quote', row)
                    self.assertEqual(row['ai_announcement']['status'], 'included')
                else:
                    self.assertFalse(source_contains_quotes(source, original))
                    self.assertTrue(source_contains_quotes(source, row))
                    if ident == 'b6bcba09295604e66207':
                        self.assertEqual(row['topics'], ['diplomacy_alliances', 'sovereignty_borders'])
                        self.assertEqual(row['secondary_narratives'], ['sovereignty_borders'])
                        self.assertIn('one-China', row['short_rationale'])
                    else:
                        self.assertEqual(row['topics'], original['topics'])
            for change in (dict(human_reviewed=True), dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([], [ident]))
                self.assertEqual(before, held)

    def test_substantive_cyber_defence_is_preserved(self):
        self.assertFalse(ai_only_security_denial(['artificial_intelligence'],
            'AI tools will protect public records against cyberattacks.'))
        self.assertFalse(ai_only_security_denial(['cyber', 'artificial_intelligence'],
            'No separate security nexus for another proposal.'))
