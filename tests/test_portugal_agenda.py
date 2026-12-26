import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import aircraft_actor_conflict


class AgendaTests(unittest.TestCase):
    def test_participant_and_transport(self):
        source = "Acompanha missão de patrulhamento da costa portuguesa em aeronave da Força Aérea Portuguesa"
        row = json.loads((ROOT / "data/government_corrections.d/2026-12-26-portugal-agenda.json").read_text())[0]
        self.assertTrue(aircraft_actor_conflict(source, row["copy_before"]["english_summary"]))
        self.assertFalse(aircraft_actor_conflict(source, row["english_summary"]))
        self.assertFalse(aircraft_actor_conflict(source, row["ticker_message"]))
        self.assertFalse(aircraft_actor_conflict("Uma aeronave acompanha a missão.", "A plane joins the patrol."))
