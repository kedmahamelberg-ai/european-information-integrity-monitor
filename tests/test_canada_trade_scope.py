import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections
from government_topic_contract import validate_topic_checks


class TradeScope(unittest.TestCase):
    def setUp(self):
        self.pin, = json.loads((ROOT / 'data/government_corrections.d/2026-12-28-canada-trade-scope.json').read_text())

    def test_require_protective_evidence(self):
        key = 'technology_supply_chains'
        def check(quote):
            validate_topic_checks(dict(relevance='related', topics=[key], topic_checks={key:quote}),
                                  [key], quote)
        with self.assertRaisesRegex(ValueError, 'sector_list_without_measure'):
            check(self.pin['evidence_quote'])
        check('The bank finances reserve production capacity to protect defence supply chains against disruptions.')
        check('We funded an emergency stockpile under the economic partnership framework focused on sectors such as energy and supply-chain resilience.')

    def test_preserve_quote_and_ai_on_replay(self):
        pin = self.pin
        for quote in (pin['quote_before'], pin['evidence_quote']):
            verdict = {'status':'excluded','reason':'no_ai_in_saved_monitor_record'}
            row = dict(pin['reviewed_identity'], **pin['reviewed_fields_before'],
                       classification_status='provisional', id=pin['id'], relevance='related',
                       ai_announcement=verdict.copy(), evidence_quote=quote)
            for change in ({'human_reviewed':True}, {'evidence_quote':'different'},
                           {'source_revision_pending':True}, {'topics':['civil_protection']},
                           {'source_text_sha256':'0'*64}):
                item = dict(row, **change)
                self.assertFalse(apply_confirmed_corrections([item], [pin])[0])
                self.assertEqual(item, dict(row, **change))
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [pin]), ([row['id']], []))
                self.assertEqual(row['evidence_quote'], pin['evidence_quote'])
                self.assertEqual(row['ai_announcement'], verdict)
                self.assertFalse(row['topics'])
                self.assertFalse(row['related'])
                self.assertFalse(row['human_reviewed'])
