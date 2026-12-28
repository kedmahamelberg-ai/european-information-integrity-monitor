import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections


class NestedQuoteTests(unittest.TestCase):
    pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-28-csc-quotations.json').read_text())

    pins += json.loads((ROOT / 'data/government_corrections.d/2026-12-28-canada-advisories.json').read_text())

    def row(self, pin):
        return dict(copy.deepcopy(pin['quote_context']), **pin['reviewed_identity'],
                    id=pin['id'], classification_status='provisional', related=True,
                    country_code='CA', **copy.deepcopy(pin.get('institutional_security_review', {})))

    def test_exact_source_and_replay(self):
        for pin in self.pins:
            item = self.row(pin)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item], [pin]), ([pin['id']], []))
                for record in [item] + item['roles'] + item['viewpoints']:
                    self.assertIn(record['evidence_quote'], pin['reviewed_source_text'])
                self.assertFalse(item.get('human_reviewed'))

    def test_reject_stale_or_partial_rows_and_bad_paths_atomically(self):
        pin = next(p for p in self.pins if len(p['quote_edits']) == 4)
        for changes, edits in [
            ({'human_reviewed': True}, {}), ({'source_reviewed': True}, {}),
            ({'source_revision_pending': True}, {}), ({'url': 'changed'}, {}),
            ({'roles': list(reversed(pin['quote_context']['roles']))}, {}),
            ({'evidence_quote': pin['quote_edits']['evidence_quote']}, {}),
            ({}, {'reviewed_source_text': pin['reviewed_source_text'].upper()}),
            ({}, {'quote_edits': dict(pin['quote_edits'], topics='invalid field')}),
            ({}, {'quote_edits': dict(pin['quote_edits'], evidence_quote='unsupported paraphrase')}),
        ]:
            item = dict(self.row(pin), **changes)
            prior = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [dict(pin, **edits)]), ([], [pin['id']]))
            self.assertEqual(item, prior)

    def test_institutional_security_requires_exact_prior_topics(self):
        for pin in self.pins:
            if "institutional_security_review" not in pin:
                continue
            row = self.row(pin)
            stale = dict(row, topics=['other_security', 'cyber'])
            self.assertEqual(apply_confirmed_corrections([stale], [pin]), ([], [pin['id']]))
            self.assertEqual(stale['topics'], ['other_security', 'cyber'])
            self.assertEqual(apply_confirmed_corrections([row], [pin]), ([pin['id']], []))
            self.assertEqual(row['topics'], ['other_security'])
            self.assertEqual(row['primary_narrative'], 'other_security')
            self.assertEqual(row['secondary_narratives'], [])

    def test_phone_and_drug_seizures_and_ticker_pins(self):
        from government_topic_contract import topic_rationale_conflicts
        for pin in json.loads((ROOT / 'data/government_corrections.d/2026-12-28-mission-collins-bay.json').read_text()):
            item = self.row(pin)
            if 'cyber' in item['topics']:
                self.assertTrue(topic_rationale_conflicts(item['short_rationale'], item['topics']))
            item['ticker_message'] = 'Different subsequent ticker'
            prior = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [pin]), ([], [pin['id']]))
            self.assertEqual(item, prior)
            item['ticker_message'] = pin['institutional_ticker']['before']
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item], [pin]), ([pin['id']], []))
                self.assertEqual(item['topics'], ['other_security'])
                self.assertEqual(item['ticker_message'], pin['institutional_ticker']['after'])
                self.assertNotIn('major', item['ticker_message'])
                self.assertFalse(topic_rationale_conflicts(item['short_rationale'], item['topics']))

    def test_institutional_security_and_source_bound_copy(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-28-institutional-safety.json').read_text())
        self.assertEqual(len(pins), 15)
        for pin in pins:
            item = self.row(pin)
            changes = [{'topics': ['cyber']}, {'human_reviewed': True}, {'model_evaluation_hold': True}]
            for key, field in [('institutional_ticker', 'ticker_message'), ('institutional_summary', 'english_summary')]:
                if key in pin:
                    item[field] = pin[key]['before']
                    changes.append({field: 'Newer copy'})
            for change in changes:
                stale = dict(item, **change)
                before = copy.deepcopy(stale)
                self.assertEqual(apply_confirmed_corrections([stale], [pin]), ([], [pin['id']]))
                self.assertEqual(stale, before)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item], [pin]), ([pin['id']], []))
                self.assertEqual(item['topics'], ['other_security'])
                for record in [item] + item['roles'] + item['viewpoints']:
                    self.assertIn(record['evidence_quote'], pin['reviewed_source_text'])
                if 'institutional_summary' in pin:
                    self.assertIn('estimated institutional value at $78,300', item['english_summary'])

    def test_generic_tip_line_does_not_confirm_specialist_labels(self):
        from collect_government_news import check_institutional_evidence, TopicCoverageError
        source = json.loads((ROOT / 'data/government_corrections.d/2026-12-28-institutional-safety.json').read_text())[0]['reviewed_source_text']
        quote = 'may threaten the safety and security of visitors, inmates, and staff'
        for topic in ['terrorism_organised_crime', 'critical_infrastructure', 'civil_protection',
                      'cyber', 'health_biosecurity']:
            with self.assertRaises(TopicCoverageError):
                check_institutional_evidence(source, {topic: quote})
        check_institutional_evidence(source, {'other_security': quote})
        specific = 'Police identified an organised drug trafficking network'
        check_institutional_evidence(specific + '. ' + source, {'terrorism_organised_crime': specific})
