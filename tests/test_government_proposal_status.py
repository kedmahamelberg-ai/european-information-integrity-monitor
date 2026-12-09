"""Keep a cabinet proposal distinct from an enacted constitutional change."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import copy_fact_issues
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class MontenegroProposalStatus(unittest.TestCase):
    def test_source_bound_copy_and_metadata_repair(self):
        row = json.loads((ROOT / 'data/government_corrections.d' /
                          '2026-12-09-montenegro-proposal-status.json').read_text())[0]
        source = row['reviewed_source_text']
        before, after = row['metadata_before'], row['metadata_after']
        self.assertIn('published 20 October', row['review_note'])
        self.assertTrue(copy_fact_issues(source, {
            key: before[key] for key in ('english_summary', 'ticker_message')}))
        self.assertEqual(copy_fact_issues(source, {
            key: after[key] for key in ('english_summary', 'ticker_message')}), [])
        item = {**row['reviewed_identity'], **copy.deepcopy(before),
                'id': row['id'], 'country_code': 'ME',
                'published_date': '2026-10-20', 'classification_status': 'provisional',
                'topics': [], 'ai_announcement': {'status': 'excluded',
                    'reason': 'no_ai_in_saved_monitor_record'}}
        self.assertEqual(source_evidence_fingerprint(item),
                         row['source_evidence_fingerprint'])
        accepted, held = apply_confirmed_corrections([item], [row])
        self.assertEqual((accepted, held), ([row['id']], []))
        for field in after:
            self.assertEqual(item[field], after[field])
        self.assertEqual(item['published_date'], '2026-10-20')
        self.assertEqual(item['topics'], [])
        self.assertEqual(item['ai_announcement']['status'], 'excluded')
        self.assertEqual(apply_confirmed_corrections([item], [row]),
                         ([row['id']], []))


if __name__ == '__main__':
    unittest.main()
