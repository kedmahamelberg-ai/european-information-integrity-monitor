import copy
import json
from pathlib import Path
import unittest

from collect_government_news import topic_source_passages
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class BillExcerpts(unittest.TestCase):
    def test_bill_boundaries_and_checkpoint(self):
        path = Path(__file__).resolve().parents[1] / 'data' / 'government_corrections.json'
        row = json.loads(Path(__file__).with_name('fixture_bill_excerpts.json').read_text())
        step = next(c for c in load_confirmed_corrections(path) if c['id'] == row['id'])
        source = step['reviewed_source_text']
        passages = list(topic_source_passages(source).values())
        self.assertEqual(' '.join(passages), source)
        for quote in step['bill_evidence'].values():
            self.assertIn(quote, passages)
        self.assertNotIn(row['evidence_quote'], passages)
        for public in (False, True):
            item = dict(copy.deepcopy(row), **copy.deepcopy(step['private_before']))
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item], [step], public=public), ([row['id']], []))
                self.assertTrue(item['evidence_quote'].startswith('H.R. 5517,'))
                self.assertEqual(item['topics'], row['topics'])
                for field, value in step['private_after'].items():
                    if public:
                        self.assertNotIn(field, item)
                    else:
                        self.assertEqual(item[field], value)
        stale = dict(row, topic_evidence={'civil_protection':'Changed'})
        self.assertEqual(apply_confirmed_corrections([stale], [step]), ([], [row['id']]))
        self.assertEqual(stale['evidence_quote'], row['evidence_quote'])
