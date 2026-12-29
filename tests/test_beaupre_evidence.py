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

    def test_advisory_paraphrases_are_not_literal(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-28-aquatics.json').read_text())
        pins += json.loads((ROOT / 'data/government_corrections.d/2026-12-28-north-york-london.json').read_text())
        pins += json.loads((ROOT / 'data/government_corrections.d/2026-12-29-chaudiere.json').read_text())
        pins += json.loads((ROOT / 'data/government_corrections.d/2026-12-29-barrie-halifax-gaspe.json').read_text())
        pins += json.loads((ROOT / 'data/government_corrections.d/2026-12-29-winnipeg-ottawa.json').read_text())
        self.assertEqual(len(pins), 11)
        for pin in pins:
            with self.subTest(id=pin['id']):
                row = dict(copy.deepcopy(pin['quote_context']), **pin['reviewed_identity'],
                           id=pin['id'], country_code='CA', classification_status='provisional',
                           relevance='not_related', related=False, topics=[])
                source = pin['reviewed_source_text']
                self.assertFalse(source_contains_quotes(source, row))
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [pin]), ([pin['id']], []))
                    self.assertTrue(source_contains_quotes(source, row))
                    self.assertEqual(row['topics'], [])
                    self.assertFalse(row.get('human_reviewed'))

    def test_exact_excerpts_preserve_advisory_and_joint_statement_labels(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-st-thomas-finance.json').read_text())
        self.assertEqual(len(pins), 2)
        for pin in pins:
            with self.subTest(id=pin['id']):
                related = pin['id'] == '3ddd3a4e127939fe121c'
                topics = ['military_defence', 'economic_financial_security',
                          'technology_supply_chains', 'diplomacy_alliances'] if related else []
                row = dict(copy.deepcopy(pin['quote_context']), **pin['reviewed_identity'],
                           id=pin['id'], country_code='CA', classification_status='provisional',
                           relevance='related' if related else 'not_related',
                           related=related, topics=list(topics))
                source = pin['reviewed_source_text']
                self.assertFalse(source_contains_quotes(source, row))
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [pin]), ([pin['id']], []))
                    self.assertTrue(source_contains_quotes(source, row))
                    self.assertEqual(row['topics'], topics)
                    self.assertEqual(row['roles'], pin['quote_context']['roles'])
                    self.assertFalse(row.get('human_reviewed'))
