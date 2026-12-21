import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from government_copy_contract import unsupported_copy_artifacts


class CrustCraftCopyTests(unittest.TestCase):
    def test_expansion_funding_and_joined_ticker(self):
        row = json.loads((ROOT / "data/government_corrections.d/2026-12-21-crust-craft.json").read_text())[0]
        source = "Growing Canada’s food processing sector is essential to strengthening our food security"
        rejected = {"ticker_message": "The minister says the expansion will strengthen foodsecurity."}
        self.assertIn({"field": "ticker_message", "artifact": "foodsecurity"},
                      unsupported_copy_artifacts(source, rejected))
        self.assertTrue(row["rejected_topic_copy_only"])
        for field, limit in (("ticker_message", 18), ("english_summary", 45)):
            self.assertIn("up to $2 million over several years", row[field])
            self.assertLessEqual(len(row[field].split()), limit)
            self.assertFalse(unsupported_copy_artifacts(source, {field: row[field]}))
