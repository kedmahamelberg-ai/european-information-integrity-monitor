"""Keep grant negotiation status precise without changing AI qualification."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as collector
import government_audit_backfill as backfill
from government_reviews import apply_confirmed_corrections, source_evidence_fingerprint


class IcelandAIGrantHeadlineTests(unittest.TestCase):
    def setUp(self):
        self.fixture = json.loads((ROOT / 'tests/fixtures/iceland-ai-grant-invitation-headline.json').read_text())
        self.correction = self.fixture['correction']
        self.item = self.fixture['private_record']

    def test_complete_native_source_supports_invitation_and_actual_named_ai_projects(self):
        c = self.correction
        self.assertEqual(hashlib.sha256(c['reviewed_source_text'].encode()).hexdigest(), c['reviewed_source_sha256'])
        self.assertEqual(source_evidence_fingerprint(self.item), c['source_evidence_fingerprint'])
        self.assertIn(c['native_decision_quote'], c['reviewed_source_text'])
        self.assertIn('að ganga til samninga um nýja styrki', c['native_decision_quote'])
        self.assertIn(c['native_ai_quote'], c['reviewed_source_text'])
        self.assertIn('gervigreindarstýrðs vatnsskurðarþjarks fyrir fiskvinnslu', c['reviewed_source_text'])
        self.assertIn('7. desember 2026', c['reviewed_source_text'])
        self.assertEqual(self.item['published_date'], '2026-12-07')
        self.assertEqual(self.item['ai_announcement']['status'], 'included')
        self.assertEqual(self.item['topics'], [])

    def test_headline_only_repair_preserves_completed_seed_and_every_other_saved_field(self):
        item = copy.deepcopy(self.item)
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.correction]), ([item['id']], []))
        expected = copy.deepcopy(before)
        expected['ai_announcement']['headline'] = self.correction['ai_announcement']['headline']
        self.assertEqual(item, expected)
        self.assertEqual(item['ai_announcement_attempt']['status'], 'completed')
        self.assertNotIn('source_text_sha256', item)
        self.assertEqual(apply_confirmed_corrections([item], [self.correction]), ([item['id']], []))
        public = copy.deepcopy(before)
        apply_confirmed_corrections([public], [self.correction], public=True)
        self.assertEqual(public['ai_announcement'], expected['ai_announcement'])
        self.assertNotIn('ai_announcement_attempt', public)

    def test_stale_signed_failed_or_broader_corrections_cannot_change_the_record(self):
        for change in [{'human_reviewed': True}, {'source_text_sha256': 'f' * 64},
                       {'source_revision_pending': True}, {'classification_status': 'needs_review'},
                       {'ai_announcement_attempt': {'status': 'failed'}},
                       {'ai_announcement_attempt': {'status': 'started'}},
                       {'title': 'Changed official article'},
                       {'ai_announcement': {'status': 'excluded', 'reason': 'completed_source_decision'}}]:
            item = {**copy.deepcopy(self.item), **change}
            original = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.correction]), ([], [item['id']]))
            self.assertEqual(item, original)
        for change in [{'ai_announcement': {**self.correction['ai_announcement'], 'summary': 'Rewritten summary.'}},
                       {'review_scope': ['ai_announcement']}, {'topics': ['artificial_intelligence']},
                       {'native_decision_quote': 'A sentence absent from the source.'},
                       {'reviewed_source_text': self.correction['reviewed_source_text'] + ' Changed.'}]:
            correction = {**copy.deepcopy(self.correction), **change}
            item = copy.deepcopy(self.item)
            self.assertEqual(apply_confirmed_corrections([item], [correction]), ([], [item['id']]))
            self.assertEqual(item, self.item)

    def test_approved_invitation_is_not_an_awarded_grant_but_real_or_mixed_awards_are_not_blocked(self):
        source = ('The board approved inviting representatives of45projects to enter grant agreements. '
                  'The named projects include an artificial intelligence layer for schools.')
        bad = {'substantive': True, 'evidence_quote': 'an artificial intelligence layer for schools',
               'headline': 'Iceland Approves Grants for AI Projects',
               'summary': 'Iceland invited AI projects to negotiate grant agreements.'}
        with self.assertRaisesRegex(collector.ModelOutputError, 'grant_invitation_overstated'):
            collector.validate_ai_announcement_output(source, bad)
        good = {**bad, 'headline': self.correction['ai_announcement']['headline']}
        self.assertEqual(collector.validate_ai_announcement_output(source, good)['status'], 'included')
        for text in ['The board approved grants forAIprojects.',
                     source + ' A separate programme awarded grants for completed AI projects.']:
            self.assertFalse(collector.grant_invitation_overstatement(text, bad['headline']))
        self.assertFalse(collector.grant_invitation_overstatement(source, 'Iceland Approves AI Grant Negotiations'))

    def test_collector_prompt_preserves_the_approved_action_without_resetting_audit_policy(self):
        from test_government_topic_contract import TopicContractTests
        fixture = TopicContractTests()
        response = {'substantive': False, 'evidence_quote': '', 'headline': '', 'summary': ''}
        with patch.dict(collector.os.environ, OPENAI_API_KEY='test'), fixture.call_classifier(response) as request:
            collector.ask_openai('The board approved inviting applicants to enter AI grant agreements.', False,
                                 ai_announcement=True)
        task = json.loads(request.call_args.args[0].data)['input'][0]['content']
        self.assertIn('An approved invitation to negotiate or enter grant agreements is not an awarded grant', task)
        self.assertEqual(backfill.policy_hash(), json.loads((ROOT / 'config/government_source_audit_backfill.json').read_text())['policy_sha256'])
        self.assertEqual(collector.CLASSIFIER_PROMPT_VERSION, 'government-hybrid-7')


if __name__ == '__main__':
    unittest.main()
