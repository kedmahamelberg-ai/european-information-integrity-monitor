import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import unsupported_copy_artifacts


class MetalOriginTests(unittest.TestCase):
    def test_exact_origin_substitution(self):
        row = json.loads((ROOT / 'data/government_corrections.d/2026-12-20-canada-metals.json').read_text())[0]
        source = 'Tariff depends on where steel was melted and poured or aluminum smelted and cast.'
        for field in ('short_english_summary', 'summary', 'english_summary', 'ticker_message'):
            before = {field: row['copy_before']['english_summary']}
            self.assertIn({'field':field,'artifact':'imprecise_metal_origin_test'},
                          unsupported_copy_artifacts(source, before))
            self.assertFalse(unsupported_copy_artifacts(source, {field:row['english_summary']}))
            self.assertFalse(unsupported_copy_artifacts('Other tariff rules', before))
            self.assertFalse(unsupported_copy_artifacts(source+' Based on where the metal was first processed.', before))
        self.assertIn('steel melted and poured in Russia', row['english_summary'])
        self.assertIn('aluminum smelted and cast there', row['english_summary'])
