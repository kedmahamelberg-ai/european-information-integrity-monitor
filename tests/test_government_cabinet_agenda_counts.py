"""A personnel sublist must not become the count of all cabinet matters."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import cabinet_agenda_count_issues, copy_fact_issues
from government_reviews import apply_confirmed_corrections
import government_audit_backfill as backfill


class CabinetAgendaCountTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads((ROOT / 'tests/fixtures/montenegro-numbered-agenda-summary.json').read_text())
        self.source = self.fixture['source']['text']
        self.review = self.fixture['correction']

    def test_exact_native_source_rejects_the_published_nested_count(self):
        self.assertEqual(len(self.source), 4399)
        self.assertEqual(hashlib.sha256(self.source.encode()).hexdigest(), self.review['reviewed_source_sha256'])
        issues = copy_fact_issues(self.source, self.review['copy_before'])
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0]['field'], 'english_summary')
        self.assertIn('13 main headings and 27 leaf entries', issues[0]['explanation'])
        self.assertFalse(copy_fact_issues(self.source, {'english_summary': self.review['english_summary']}))
        self.assertLessEqual(len(self.review['english_summary'].split()), 45)

    def test_valid_main_leaf_and_explicit_personnel_counts_are_not_rejected(self):
        for value in ['The Cabinet decided on 13 listed matters.',
                      'The Cabinet decided on 27 items.',
                      'The Cabinet approved 15 personnel items.',
                      'There are 15 personnel proposals within the final heading.']:
            self.assertFalse(cabinet_agenda_count_issues(self.source, {'summary': value}), value)

    def test_english_marker_and_spelled_count_follow_the_same_hierarchy(self):
        source = self.source.replace('odlučila o:', 'decided on:')
        self.assertTrue(cabinet_agenda_count_issues(source, {'summary': 'The Cabinet decided on fifteen listed matters.'}))

    def test_flat_incomplete_or_unrecognized_agendas_abstain(self):
        claim = {'summary': 'The Cabinet decided on 15 listed matters.'}
        flat = 'The Cabinet decided on: ' + ' '.join(f'{n}. A proposal.' for n in range(1, 16))
        for source in [flat, self.source.replace('13.7.', '13.17.'),
                       self.source.replace('odlučila o:', 'discussed:'), 'No numbered source was supplied.']:
            self.assertFalse(cabinet_agenda_count_issues(source, claim))

    def test_scoped_repair_preserves_completed_and_failed_private_provenance(self):
        for attempt in [{'status': 'completed', 'fingerprint': 'retained-complete'},
                        {'status': 'failed', 'fingerprint': 'retained-failure'}]:
            item = copy.deepcopy(self.fixture['private_record'])
            item['ai_announcement_attempt'] = attempt
            before = copy.deepcopy(item)
            changed, held = apply_confirmed_corrections([item], [self.review])
            self.assertEqual((changed, held), ([item['id']], []))
            expected = {**before, 'english_summary': self.review['english_summary'],
                        'source_text_sha256': self.review['source_text_sha256']}
            self.assertEqual(item, expected)
            self.assertNotIn('source_reviewed', item)
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([item['id']], []))
            self.assertEqual(item, expected)

    def test_signed_stale_or_revised_copy_is_not_overwritten(self):
        for field, value in [('human_reviewed', True), ('url', 'https://example.com/changed'),
                             ('english_summary', 'A later source-reviewed correction.'),
                             ('source_text_sha256', '0' * 64)]:
            item = {**copy.deepcopy(self.fixture['private_record']), field: value}
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([], [item['id']]))
            self.assertEqual(item, before)

    def test_historical_policy_is_not_reset_for_this_copy_guard(self):
        profile = json.loads((ROOT / 'config/government_source_audit_backfill.json').read_text())
        self.assertEqual(backfill.policy_hash(), profile['policy_sha256'])


if __name__ == '__main__':
    unittest.main()
