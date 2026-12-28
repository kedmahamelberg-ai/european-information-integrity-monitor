import sys
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as gov


class ScopeTests(unittest.TestCase):
    source = ('Together, these investments are expected to generate $3.7 billion in revenue '
              'and support more than 9,900 jobs. One recipient uses AI for bridge inspections. '
              'The expansion could create 12 jobs.')

    def test_project_only_and_wrong_verb_are_rejected(self):
        for text in ['One company expects 12 jobs.', 'AI creates 9,900 jobs.',
                     'The investments will support 9,900 jobs.',
                     'The investments support more than 9,900 jobs.']:
            with self.subTest(text=text), self.assertRaisesRegex(gov.ModelOutputError, 'portfolio_job_scope|jobs_forecast'):
                gov.validate_ai_announcement_output(self.source, dict(substantive=True,
                    evidence_quote='One recipient uses AI for bridge inspections.',
                    headline='AI bridge project', summary='AI inspection. '+text))

    def test_qualified_portfolio_and_single_project(self):
        self.assertIsNone(gov.ai_scope_issue(self.source, 'Portfolio includes AI',
            'Investments are expected to support over 9900 jobs. One project could create 12 jobs.'))
        self.assertIsNone(gov.ai_scope_issue('One grant could create 12 jobs.', 'Grant', 'It could create 12 jobs.'))

    def test_scope_and_modality(self):
        original = 'The office strongly recommends review of translations and requires professional review of high-impact work.'
        self.assertTrue(gov.ai_scope_issue(original, '', 'Staff must review all translations.'))
        self.assertIsNone(gov.ai_scope_issue(original, '', 'Experts must review high-impact translations.'))
        self.assertTrue(gov.ai_scope_issue('Partners donated 1,500 AI licenses and 100 robotics kits.', '',
            'A separate donation of 100 robotics kits.'))
