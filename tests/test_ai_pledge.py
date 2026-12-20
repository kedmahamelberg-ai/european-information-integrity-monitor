import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import (ModelOutputError, unilateral_ai_offer_as_joint_pledge,
                                     validate_ai_announcement_output)


class BilateralAITests(unittest.TestCase):
    def test_retained_offer(self):
        row = json.loads((ROOT / 'data/government_corrections.d/2026-12-20-china-kenya.json').read_text())[0]
        source = row['reviewed_source_text']
        with self.assertRaisesRegex(ModelOutputError, 'joint_pledge_not_supported'):
            validate_ai_announcement_output(source, dict(row['ai_announcement_before'], substantive=True))
        self.assertEqual(validate_ai_announcement_output(source, dict(row['ai_announcement'], substantive=True)),
                         row['ai_announcement'])

    def test_joint_commitment_elsewhere_in_release(self):
        offer = 'China is ready to work with Uzbekistan on artificial intelligence.'
        headline = 'China and Uzbekistan Pledge to Deepen Cooperation in AI Innovation'
        self.assertTrue(unilateral_ai_offer_as_joint_pledge(offer, headline))
        self.assertFalse(unilateral_ai_offer_as_joint_pledge(
            'China and Uzbekistan pledged to deepen practical cooperation in artificial intelligence. ' + offer,
            headline))
        self.assertFalse(unilateral_ai_offer_as_joint_pledge(
            offer + ' Both sides agreed on AI cooperation.', headline))
