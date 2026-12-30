from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import load_confirmed_corrections, apply_confirmed_corrections
from collect_government_news import source_contains_quotes


class EvidenceReview(unittest.TestCase):
    def test_exact_record_replay(self):
        items = {x["id"]: x for x in load_confirmed_corrections(ROOT / "data/government_corrections.json")}
        for key in ("7478a4055278b55bbf1c", "735efb5ddcc08b31fe72", "703ea3851905777023e4"):
            pin = items[key]
            row = dict(pin["quote_context"], **pin["reviewed_identity"], id=key,
                       classification_status="provisional")
            if "governance_before" in pin:
                row.update(pin["governance_before"], primary_narrative="diplomacy_alliances", source_reviewed=True)
            elif "sector_list_review" in pin:
                row.update(ai_announcement_review_version=1, topics=[],
                           ai_announcement=dict(status="excluded", reason="no_ai_in_saved_monitor_record"))
            else:
                row.update(pin["speaker_copy_before"])
            for change in (dict(human_reviewed=True), dict(evidence_quote="Changed"), dict(source_text_sha256="changed")):
                self.assertEqual(apply_confirmed_corrections([dict(row, **change)], [pin]), ([], [key]))
            for public in (False, True):
                self.assertEqual(apply_confirmed_corrections([row], [pin], public=public), ([key], []))
                self.assertTrue(source_contains_quotes(pin["reviewed_source_text"], row))
            if "governance_before" in pin:
                self.assertIn("artificial_intelligence", row["topics"])
                self.assertNotIn("space_security", row["topics"])
                self.assertIn("rapid response", row["short_rationale"])
                self.assertEqual(row["secondary_narratives"], row["topics"][1:])
                self.assertEqual(row["ai_announcement"], pin["governance_before"]["ai_announcement"])
            elif "sector_list_review" in pin:
                self.assertEqual(row["ai_announcement"]["reason"], "passing_sector_or_agenda_list")
            else:
                self.assertIn("disruption of industrial and supply chains", row["ticker_message"])
