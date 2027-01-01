import copy
import json
from pathlib import Path
import unittest

from collect_government_news import source_contains_quotes
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class TsinghuaGabon(unittest.TestCase):
    def test_outcome_and_quotes(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / 'data/government_corrections.json')
        for ident, original in json.loads(path.with_name('fixture_tsinghua_gabon.json').read_text()).items():
            step = next(c for c in cs if c['id'] == ident)
            body = step['reviewed_source_text']
            self.assertFalse(source_contains_quotes(body, original))
            for public in (False, True):
                row = copy.deepcopy(original)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [step], public=public), ([ident], []))
                    self.assertTrue(source_contains_quotes(body, row))
                    self.assertEqual(row['topics'], original['topics'])
                    self.assertLessEqual(len(row['ticker_message'].split()), 16)
                    for part in [row, *row['roles'], *row['viewpoints']]:
                        self.assertIn(part['evidence_quote'], body)
                if 'incidental_cooperation_before' in step:
                    from government_copy_contract import ai_context_only
                    self.assertTrue(ai_context_only(original['ai_announcement']['evidence_quote']))
                    from collect_government_news import validate_ai_announcement_output, ModelOutputError
                    self.assertEqual(row['ai_announcement']['status'], 'excluded')
                    self.assertTrue(ai_context_only(body[body.index('He said his country'):]))
                    for quote in (original['ai_announcement']['evidence_quote'], 'the digital economy and artificial intelligence'):
                        with self.assertRaisesRegex(ModelOutputError, "ai_announcement_only_context"):
                            validate_ai_announcement_output(body, dict(original['ai_announcement'],
                                                                     substantive=True, evidence_quote=quote))
                    self.assertFalse(ai_context_only(original['ai_announcement']['evidence_quote'].replace(
                        ', and create further growth drivers', ', and finance a new research institute')))
                    self.assertEqual(row['ai_announcement_source_reviewed_sha256'], step['reviewed_source_sha256'])
                    changed = dict(original, ai_announcement=dict(original['ai_announcement'], headline="changed"))
                    self.assertEqual(apply_confirmed_corrections([changed], [step]), ([], [ident]))
                else:
                    self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                    self.assertIn('artificial_intelligence', row['topics'])

    def test_specific_ai_action(self):
        from government_copy_contract import ai_context_only
        self.assertFalse(ai_context_only("They will deepen cooperation in areas including artificial intelligence "
                                         "and green economy by funding an AI research centre."))
