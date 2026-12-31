import copy
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class TelecomCoordination(unittest.TestCase):
    def test_exact_excerpts_and_attribution(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_telecom_coordination.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            pin = step.get('literal_excerpt_followup', step)
            row = copy.deepcopy(original)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                for part in [row, *row['viewpoints'], *row['roles']]:
                    self.assertIn(part['evidence_quote'], pin['reviewed_source_text'])
                self.assertEqual(row['topics'], [k for k in original['topics'] if k != 'information_influence'])
                self.assertIn('Wang urges', row['ticker_message'])
                self.assertIn('Quang backs', row['ticker_message'])
                for field in ('ai_announcement', 'english_summary'):
                    self.assertEqual(row[field], original[field])
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(topics=[]),dict(ticker_message="Changed"),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)

    def test_collector_guidance_preserves_historical_policy(self):
        import inspect
        import collect_government_news as collector
        import government_audit_backfill as backfill
        self.assertIn('online fraud alone do not establish information_influence',
                      inspect.getsource(collector.ask_openai))
        policy = Path(__file__).resolve().parents[1] / "config/government_source_audit_backfill.json"
        self.assertEqual(backfill.policy_hash(), json.loads(policy.read_text())['policy_sha256'])
