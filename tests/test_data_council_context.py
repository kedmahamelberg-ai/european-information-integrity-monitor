import copy
import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import ai_context_only, data_prerequisite_only
from government_reviews import apply_confirmed_corrections


class DataCouncilTests(unittest.TestCase):
    def setUp(self):
        self.pin, = json.loads((ROOT / 'data/government_corrections.d/2026-12-26-iceland-data-council.json').read_text())
        self.item = dict(self.pin['before'], **self.pin['reviewed_identity'],
                         country_code='IS', id=self.pin['id'], classification_status='provisional',
                         ai_announcement_attempt={'status':'completed','source_sha256':self.pin['translation_sha256']},
                         viewpoints=[{'evidence_quote':'The Data Council will bring ministries and agencies together to coordinate work on data.'}])

    def test_generic_benefit_vs_actual_policy(self):
        quote = self.item['evidence_quote']
        self.assertTrue(data_prerequisite_only(quote))
        self.assertTrue(ai_context_only(quote))
        self.assertFalse(ai_context_only(quote + ' The council will audit AI models.'))

    def test_replay_and_public_projection(self):
        for public in (False, True):
            item = copy.deepcopy(self.item)
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([item], [self.pin], public=public), ([item['id']], []))
                self.assertEqual(item['topics'], [])
                self.assertEqual(item['ai_announcement']['status'], 'excluded')
                self.assertFalse(item.get('human_reviewed'))

    def test_stale_review_and_holds(self):
        for change in (dict(human_reviewed=True), dict(source_reviewed=True), dict(source_revision_pending=True),
                       dict(ai_announcement_attempt={'status':'failed'}), dict(short_rationale='revised')):
            item = dict(self.item, **change)
            snapshot = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.pin]), ([], [item['id']]))
            self.assertEqual(item, snapshot)
