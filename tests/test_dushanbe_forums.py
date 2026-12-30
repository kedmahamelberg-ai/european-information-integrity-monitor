import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import ai_forum_list_only, validate_ai_announcement_output, ModelOutputError
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections


class ForumEvidence(unittest.TestCase):
    def test_exact_review_and_stale_holds(self):
        pin, geo = json.loads((ROOT / 'data/government_corrections.d/2026-12-30-dushanbe-geoheritage.json').read_text())
        merged = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        self.assertIn(geo['evidence_quote'], geo['reviewed_source_text'])
        prior = pin['prior_agent_review']
        with self.assertRaisesRegex(ModelOutputError, 'only_forum_name'):
            validate_ai_announcement_output(pin['reviewed_source_text'], dict(substantive=True,
                evidence_quote=prior['evidence_quote'], headline='AI cooperation', summary='AI cooperation'))
        self.assertFalse(ai_forum_list_only('China initiated the World Artificial Intelligence Cooperation Organization.'))
        for public in (False, True):
            row = dict(pin['reviewed_identity'], **prior, source_reviewed=True, classification_status='provisional',
                       primary_narrative='diplomacy_alliances', secondary_narratives=['artificial_intelligence'],
                       ai_announcement_review_version=1, ai_announcement=dict(status='legacy_security_ai',
                                                                          reason='existing_ai_topic'))
            for change in (dict(human_reviewed=True), dict(english_summary='Changed'), dict(title='New'),
                           dict(ai_announcement_attempt={'status': 'failed'})):
                self.assertEqual(apply_confirmed_corrections([dict(row, **change)], merged, public=public),
                                 ([], [row['id']]))
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], merged, public=public), ([row['id']], []))
                self.assertEqual(row['topics'], ['diplomacy_alliances'])
                self.assertEqual(row['ai_announcement']['status'], 'excluded')
                self.assertIn(row['evidence_quote'], pin['reviewed_source_text'])
