import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections
from government_topic_contract import validate_topic_checks


class SupplyCooperation(unittest.TestCase):
    def test_require_specific_measure(self):
        key = 'technology_supply_chains'
        def check(quote):
            validate_topic_checks(dict(relevance='related', topics=[key], topic_checks={key: quote}),
                                  [key], quote)
        for text in ('promoting international cooperation in industrial and supply chains.',
                     'Strengthening cooperation on supply chains'):
            with self.assertRaisesRegex(ValueError, 'cooperation_without_measure'):
                check(text)
        check('Strengthening cooperation on supply chains to protect against shortages of essential medicines.')
        check('The fund finances emergency reserves to protect defence supply chains.')

    def test_preserve_other_labels_and_decisions(self):
        pin, = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-outbound-investment.json').read_text())
        verdict = dict(status='excluded', reason='no_ai_in_saved_monitor_record')
        row = dict(pin['reviewed_identity'], **pin['reviewed_fields_before'],
                   classification_status='provisional', id=pin['id'], relevance='related',
                   ai_announcement=verdict.copy())
        for change in ({'human_reviewed': True}, {'source_revision_pending': True},
                       {'topics': ['civil_protection']}, {'short_rationale': 'Changed'},
                       {'source_text_sha256': '0'*64}):
            item = dict(row, **change)
            self.assertFalse(apply_confirmed_corrections([item], [pin])[0])
            self.assertEqual(item, dict(row, **change))
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([row], [pin]), ([row['id']], []))
            self.assertEqual(row['topics'], ['economic_financial_security'])
            self.assertEqual(row['secondary_narratives'], [])
            self.assertEqual(row['ai_announcement'], verdict)
            self.assertFalse(row['human_reviewed'])
