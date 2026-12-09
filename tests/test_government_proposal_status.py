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
        rows = json.loads((ROOT / 'data/government_corrections.d' /
                           '2026-12-09-montenegro-proposal-status.json').read_text())
        row = next(r for r in rows if r['id'] == '6fb83496c35741c80415')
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

    def test_native_personnel_quotes_replace_paraphrases_only(self):
        rows = json.loads((ROOT / 'data/government_corrections.d' /
                           '2026-12-09-montenegro-proposal-status.json').read_text())
        row = next(r for r in rows if r['id'] == '5e04f8395278175c45e1')
        before, after = row['metadata_before'], row['metadata_after']
        source = row['reviewed_source_text']
        self.assertIn(after['evidence_quote'], source)
        self.assertIn(after['viewpoints'][0]['evidence_quote'], source)
        item = {**row['reviewed_identity'], **copy.deepcopy(before),
                'id': row['id'], 'country_code': 'ME',
                'published_date': '2026-10-15', 'classification_status': 'provisional',
                'topics': [], 'english_summary': 'Preserved factual summary',
                'ai_announcement': {'status': 'excluded',
                    'reason': 'no_ai_in_saved_monitor_record'}}
        self.assertEqual(source_evidence_fingerprint(item),
                         row['source_evidence_fingerprint'])
        self.assertEqual(apply_confirmed_corrections([item], [row]),
                         ([row['id']], []))
        self.assertEqual(item['evidence_quote'], after['evidence_quote'])
        self.assertEqual(item['viewpoints'], after['viewpoints'])
        self.assertEqual(item['english_summary'], 'Preserved factual summary')
        self.assertEqual(item['published_date'], '2026-10-15')
        self.assertEqual(item['ai_announcement']['status'], 'excluded')


if __name__ == '__main__':
    unittest.main()
