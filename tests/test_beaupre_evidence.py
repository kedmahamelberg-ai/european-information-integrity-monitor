"""Check historical and future non-security advisory evidence."""
import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections


class AdvisoryEvidence(unittest.TestCase):
    def test_nested_paraphrase_and_replay(self):
        pin, = json.loads((ROOT / 'data/government_corrections.d/2026-12-28-beaupre.json').read_text())
        source = pin['reviewed_source_text']
        row = dict(copy.deepcopy(pin['quote_context']), **pin['reviewed_identity'],
                   id=pin['id'], country_code='CA', classification_status='provisional',
                   relevance='not_related', related=False, topics=[])
        self.assertFalse(source_contains_quotes(source, row))
        human = dict(copy.deepcopy(row), human_reviewed=True)
        apply_confirmed_corrections([human], [pin])
        self.assertEqual(human['viewpoints'], pin['quote_context']['viewpoints'])
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([row], [pin]), ([pin['id']], []))
            self.assertTrue(source_contains_quotes(source, row))
            self.assertIn('where he will participate', row['viewpoints'][0]['evidence_quote'])
            self.assertFalse(row['related'])
            self.assertFalse(row.get('human_reviewed'))
