"""A terminal AI agenda entry cannot become a government AI announcement."""
import copy
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import ModelOutputError, validate_ai_announcement_output
from government_reviews import apply_confirmed_corrections


class GovernmentAITerminalList(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = json.loads((ROOT / 'data/government_corrections.d/'
                                 '2026-12-11-china-msc-ai-list.json').read_text())[0]

    def item(self):
        r = self.review
        return {'id': r['id'], 'url': r['source_url'],
                'title': 'Chinese FM meets chairman of MSC',
                'published_at': '2026-12-10T16:00:00+00:00',
                'classification_status': 'needs_review',
                'classification_error': 'unsupported_generated_copy_artifact',
                'ai_announcement': copy.deepcopy(r['ai_announcement_before']),
                'text': r['reviewed_source_text'],
                'classification_diagnostics': {'stage': 'topic_confirmation'}}

    def test_exact_source_quote_is_held_before_publication(self):
        r = self.review
        proposal = {'substantive': True,
                    'evidence_quote': r['ai_announcement_before']['evidence_quote'],
                    'headline': r['ai_announcement_before']['headline'],
                    'summary': r['ai_announcement_before']['summary']}
        with self.assertRaisesRegex(ModelOutputError,
                                    'ai_announcement_evidence_only_broad_list'):
            validate_ai_announcement_output(r['reviewed_source_text'], proposal)

    def test_source_pinned_withdrawal_changes_only_independent_ai_verdict(self):
        item = self.item()
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                         ([item['id']], []))
        self.assertEqual(item['ai_announcement'],
                         {'status': 'excluded', 'reason': 'passing_sector_or_agenda_list'})
        for field in before:
            if field != 'ai_announcement':
                self.assertEqual(item[field], before[field], field)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                         ([item['id']], []))

    def test_changed_source_or_owner_review_blocks_withdrawal(self):
        for field, value in [('title', 'Changed title'),
                             ('text', 'Changed source'),
                             ('human_reviewed', True)]:
            item = self.item(); item[field] = value
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.review]),
                             ([], [item['id']]))
            self.assertEqual(item, before)


if __name__ == '__main__':
    unittest.main()
