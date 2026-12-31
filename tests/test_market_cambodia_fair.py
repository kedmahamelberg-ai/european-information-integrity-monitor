import copy
import json
from pathlib import Path
import unittest
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class MarketCambodiaFair(unittest.TestCase):
    def test_exact_excerpts_and_security_scope(self):
        data = Path(__file__).resolve().parents[1] / 'data'
        reviews = load_confirmed_corrections(data / 'government_corrections.json')
        rows = json.loads(Path(__file__).with_name('fixture_market_cambodia_fair.json').read_text())
        for ident, original in rows.items():
            step = next(c for c in reviews if c['id'] == ident)
            pin = step.get('literal_excerpt_followup', step)
            row = copy.deepcopy(original)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], [step]), ([ident], []))
                for part in [row, *row['viewpoints'], *row['roles']]:
                    self.assertIn(part['evidence_quote'], pin['reviewed_source_text'])
                if 'green_market_before' in step:
                    self.assertEqual(row['topics'], ['climate_environment'])
                    self.assertEqual(row['primary_narrative'], 'climate_environment')
                    self.assertIn('carbon dioxide emissions', row['evidence_quote'])
                    changed = dict(original, topics=['other_security'])
                    self.assertEqual(apply_confirmed_corrections([changed], [step]), ([],[ident]))
                else:
                    self.assertEqual(row['topics'], original['topics'])
                    self.assertEqual(row['short_rationale'], original['short_rationale'])
                if step.get('sector_list_review'):
                    self.assertEqual(row['ai_announcement'], dict(status='excluded', reason='passing_sector_or_agenda_list'))
                    self.assertEqual(row['ai_announcement_source_reviewed_sha256'], step['reviewed_source_sha256'])
                    changed = dict(original, ai_announcement={'status':'included'})
                    self.assertEqual(apply_confirmed_corrections([changed], [step]), ([],[ident]))
                else:
                    self.assertEqual(row['ai_announcement'], original['ai_announcement'])
                for field in ('english_summary',):
                    self.assertEqual(row[field], original[field])
                for old, new in zip(original['viewpoints'], row['viewpoints']):
                    self.assertEqual(new, dict(old, evidence_quote=new['evidence_quote']))
            for change in (dict(human_reviewed=True),dict(evidence_quote='Changed'),
                           dict(source_text_sha256='changed')):
                held = dict(original, **change)
                before = copy.deepcopy(held)
                self.assertEqual(apply_confirmed_corrections([held], [step]), ([],[ident]))
                self.assertEqual(before, held)

    def test_only_dismiss_wrong_topic_allegation_before_quote_repair(self):
        import audit_government_sources as audit
        item = json.loads(Path(__file__).with_name('fixture_market_cambodia_fair.json').read_text())['a65da002e617b526ae41']
        issue = {'field': 'topics', 'kind': 'label', 'evidence': "Wang called on both sides to make solid preparations for high-level exchanges in the next stage and safeguard the shared strategic interests of both countries... Prak Sokhonn said he appreciates China's invitation for the Cambodian and Thai foreign ministers to hold an informal tea talk...", 'explanation': 'The saved record selects diplomacy_alliances, but its rationale does not identify a qualifying security-cooperation proposition for that topic. The cited diplomacy concerns high-level exchanges and an informal talk; the article does not describe substantive international security cooperation.'}
        self.assertTrue(audit.source_reviewed_nonfinding(item, issue))
        self.assertFalse(audit.source_reviewed_nonfinding(dict(item, topics=[]), issue))
        self.assertFalse(audit.source_reviewed_nonfinding(item, dict(issue, field='evidence_quote')))
