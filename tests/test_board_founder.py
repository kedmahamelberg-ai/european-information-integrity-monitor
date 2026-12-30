import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from collect_government_news import validate_ai_announcement_output, ModelOutputError
from government_copy_contract import ai_quote_only_credential


class BoardFounder(unittest.TestCase):
    def test_board_biography(self):
        pin, = json.loads((ROOT / 'data/government_corrections.d/2026-12-30-board-founder.json').read_text())
        result = dict(pin['ai_announcement_before'], substantive=True)
        source = pin['reviewed_source_text']
        with self.assertRaisesRegex(ModelOutputError, 'only_personnel_credential'):
            validate_ai_announcement_output(source, result)
        self.assertTrue(ai_quote_only_credential(source, 'AI-driven technology platform'))
        self.assertFalse(ai_quote_only_credential(source + ' The board will deploy AI to assess applications.', result['evidence_quote']))
        action = 'The appointee is co-founder of a platform that the board will pilot for AI inspections.'
        self.assertFalse(ai_quote_only_credential(action, action))
        self.assertFalse(ai_quote_only_credential(result['evidence_quote'], result['evidence_quote']))
