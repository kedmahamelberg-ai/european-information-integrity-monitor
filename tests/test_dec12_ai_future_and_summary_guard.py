"""Pin the two Dec 12 source-reviewed publication defects and their guards."""
import copy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as collector
from government_copy_contract import unsupported_copy_artifacts
from government_reviews import (apply_confirmed_corrections,
                                source_evidence_fingerprint,
                                source_identity_fingerprint)


class Dec12AIFutureAndSummaryGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rows = json.loads((ROOT / 'data/government_corrections.d' /
                           '2026-12-12-iceland-malta-ai-copy.json').read_text())
        cls.iceland, cls.malta = rows
        cls.portugal = json.loads((ROOT / 'data/government_corrections.d' /
                                   '2026-12-12-portugal-ai-quote-boundary.json').read_text())[0]

    def malta_item(self):
        row = self.malta
        item = {**row['reviewed_identity'], 'id': row['id'],
                'classification_status': 'provisional',
                'english_summary': row['copy_before']['english_summary'],
                'ai_announcement': copy.deepcopy(row['ai_announcement_before']),
                'ai_announcement_attempt': {'status': 'completed',
                    'source_sha256': row['ai_announcement_attempt_source_sha256']},
                'topics': [], 'ticker_message': 'Malta inaugurated a school refurbishment.'}
        self.assertEqual(source_evidence_fingerprint(item), row['source_evidence_fingerprint'])
        self.assertEqual(source_identity_fingerprint(item), row['source_identity_fingerprint'])
        return item

    def test_generic_future_sentence_cannot_qualify_as_ai_news(self):
        source = self.malta['ai_announcement_before']['evidence_quote']
        result = {'substantive': True,
                  'evidence_quote': source,
                  'headline': 'Malta Links School Investment to AI Advances',
                  'summary': 'Malta mentioned future AI advances at a school opening.'}
        with self.assertRaisesRegex(collector.ModelOutputError,
                                    'ai_announcement_evidence_only_future_trend'):
            collector.validate_ai_announcement_output(source, result)
        specific = ('The government funded an AI question interface for '
                    'company and property information.')
        good = {**result, 'evidence_quote': specific,
                'headline': 'Iceland Funds AI Question Interface',
                'summary': 'Iceland funded an AI question interface for company data.'}
        self.assertEqual(collector.validate_ai_announcement_output(specific, good)['status'],
                         'included')

    def test_ai_review_prompt_explains_the_non_ai_investment_boundary(self):
        from test_government_topic_contract import TopicContractTests
        fixture = TopicContractTests()
        answer = {'substantive': False, 'evidence_quote': '',
                  'headline': '', 'summary': ''}
        with patch.dict(collector.os.environ, OPENAI_API_KEY='test'), \
                fixture.call_classifier(answer) as request:
            collector.ask_openai('The government opened a school and mentioned future AI advances.',
                                 False, ai_announcement=True)
        task = json.loads(request.call_args.args[0].data)['input'][0]['content']
        self.assertIn('A school, building or other non-AI investment does not become an AI', task)

    def test_both_broken_45_word_endings_are_held_before_publication(self):
        for row in (self.iceland, self.malta):
            self.assertTrue(unsupported_copy_artifacts('', row['copy_before']))
            self.assertFalse(unsupported_copy_artifacts('',
                {'english_summary': row['english_summary']}))
            self.assertLessEqual(len(row['english_summary'].split()), 45)

    def test_portugal_quote_stops_before_the_next_defence_priority(self):
        row = self.portugal
        source = row['reviewed_source_text']
        old = row['ai_announcement_before']['evidence_quote']
        new = row['ai_announcement']['evidence_quote']
        self.assertIn(old, source)
        self.assertIn(new, source)
        self.assertNotIn('6.ª', new)
        result = {'substantive': True, 'evidence_quote': old,
                  'headline': row['ai_announcement']['headline'],
                  'summary': row['ai_announcement']['summary']}
        with self.assertRaisesRegex(collector.ModelOutputError,
                                    'ai_announcement_quote_crosses_numbered_item_boundary'):
            collector.validate_ai_announcement_output(source, result)
        self.assertEqual(collector.validate_ai_announcement_output(
            source, {**result, 'evidence_quote': new})['status'], 'included')

    def test_portugal_source_review_repairs_only_quote_and_preserves_hold(self):
        row = self.portugal
        item = {**row['reviewed_identity'], 'id': row['id'],
                'classification_status': 'needs_review',
                'classification_error': 'unsupported_generated_copy_artifact',
                'ai_announcement': copy.deepcopy(row['ai_announcement_before']),
                'ai_announcement_attempt': {'status': 'completed',
                    'source_sha256': 'retained-model-input'},
                'topics': None, 'english_summary': 'Retained summary.'}
        self.assertEqual(source_evidence_fingerprint(item), row['source_evidence_fingerprint'])
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [row]), ([item['id']], []))
        self.assertEqual({k for k in set(item)|set(before) if item.get(k)!=before.get(k)},
                         {'ai_announcement'})
        self.assertEqual(item['classification_status'], 'needs_review')
        self.assertEqual(item['classification_error'], before['classification_error'])
        self.assertEqual(item['ai_announcement_attempt'], before['ai_announcement_attempt'])
        changed = {**copy.deepcopy(before), 'classification_error': 'different_failure'}
        self.assertEqual(apply_confirmed_corrections([changed], [row]),
                         ([], [changed['id']]))

    def test_source_pinned_atomic_malta_repair_preserves_other_labels(self):
        item = self.malta_item(); before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.malta]), ([item['id']], []))
        self.assertEqual({k for k in set(item)|set(before) if item.get(k)!=before.get(k)},
                         {'english_summary','ai_announcement'})
        self.assertEqual(item['ai_announcement'],
                         {'status':'excluded','reason':'incidental_future_ai_reference'})
        self.assertEqual(item['topics'], before['topics'])
        self.assertEqual(item['ai_announcement_attempt'], before['ai_announcement_attempt'])
        self.assertEqual(apply_confirmed_corrections([item], [self.malta]), ([item['id']], []))

    def test_public_export_applies_without_private_model_attempt(self):
        item = self.malta_item()
        item.pop('ai_announcement_attempt')
        self.assertEqual(apply_confirmed_corrections([item], [self.malta], public=True),
                         ([item['id']], []))
        self.assertEqual(item['ai_announcement'],
                         {'status': 'excluded', 'reason': 'incidental_future_ai_reference'})
        changed = {**self.malta_item(), 'english_summary': 'A later reviewed summary.'}
        changed.pop('ai_announcement_attempt')
        self.assertEqual(apply_confirmed_corrections([changed], [self.malta], public=True),
                         ([], [changed['id']]))

    def test_changed_source_or_reviewed_decision_is_not_overwritten(self):
        for change in ({'human_reviewed': True}, {'source_revision_pending': True},
                       {'source_text_sha256': 'f'*64},
                       {'ai_announcement_attempt': {'status':'failed'}},
                       {'ai_announcement': {'status':'excluded','reason':'later_review'}}):
            item = {**self.malta_item(), **change}; before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.malta]),
                             ([], [item['id']]))
            self.assertEqual(item, before)
        altered = copy.deepcopy(self.malta)
        altered['reviewed_source_text'] += ' Later revision.'
        item = self.malta_item()
        self.assertEqual(apply_confirmed_corrections([item], [altered]),
                         ([], [item['id']]))


if __name__ == '__main__':
    unittest.main()
