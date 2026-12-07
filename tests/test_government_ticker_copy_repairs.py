import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import apply_confirmed_corrections
import collect_government_news as collector


class GovernmentTickerCopyRepairs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        wanted = {'3bb0b529c177ee709677', 'ea5fdead96fcb4967c72'}
        # Exercise the original copy-only contract independently of a later,
        # separately tested source-backed topic correction on the same record.
        cls.repairs = [r.get('prior_copy_review', r)
                       for r in json.loads((ROOT / 'data/government_corrections.json').read_text())
                       if r['id'] in wanted]

    def item(self, review):
        return {**review['reviewed_identity'], **review['copy_before'], 'id': review['id'],
                'classification_status': 'provisional', 'human_reviewed': False,
                'topics': ['unchanged_topic'], 'roles': [], 'viewpoints': [],
                'ai_announcement': {'status': 'unverified', 'reason': 'previous_failed_input'},
                'ai_announcement_attempt': {'status': 'failed', 'source': 'retained private seed'}}

    def test_actual_malformed_tickers_are_held_before_new_output_can_be_saved(self):
        self.assertEqual(len(self.repairs), 2)
        for review in self.repairs:
            self.assertTrue(unsupported_copy_artifacts('', {'ticker_message': review['copy_before']['ticker_message']}))
            self.assertFalse(unsupported_copy_artifacts('', {'ticker_message': review['ticker_message']}))

    def test_valid_compounds_and_literal_source_quotations_remain_allowed(self):
        for value in ['A U.S.-led mission uses state-of-the-art equipment.', 'The army remains capable.']:
            self.assertFalse(unsupported_copy_artifacts('', {'ticker_message': value}))
        literal = 'The source literally ends with a capable.'
        self.assertFalse(unsupported_copy_artifacts(literal, {'evidence_quote': literal}))

    def test_copy_only_repair_preserves_classification_and_failed_request_pins(self):
        for review in self.repairs:
            item = self.item(review)
            expected = copy.deepcopy(item)
            expected.update({field: review[field] for field in review['review_scope']})
            expected['source_text_sha256'] = review['source_text_sha256']
            self.assertEqual(apply_confirmed_corrections([item], [review]), ([review['id']], []))
            self.assertEqual(item, expected)
            self.assertTrue(collector.ai_model_review_held(item))
            self.assertNotIn('source_reviewed', item)
            self.assertEqual(apply_confirmed_corrections([item], [review]), ([review['id']], []))
            self.assertEqual(item, expected)

    def test_changed_source_copy_and_signed_decisions_are_not_overwritten(self):
        review = self.repairs[0]
        for field, value in [('url', 'https://example.com/new'), ('ticker_message', 'A later reviewed sentence.'),
                             ('source_text_sha256', '0' * 64), ('human_reviewed', True)]:
            item = self.item(review)
            item[field] = value
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [review['id']]))
            self.assertEqual(item, before)

    def test_copy_review_cannot_change_labels_or_release_an_ai_decision(self):
        for key, value in [('topics', []), ('reviewed_ai_announcement', {'substantive': True}), ('copy_only', 'yes')]:
            review = copy.deepcopy(self.repairs[0])
            review[key] = value
            item = self.item(review)
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [review]), ([], [review['id']]))
            self.assertEqual(item, before)
