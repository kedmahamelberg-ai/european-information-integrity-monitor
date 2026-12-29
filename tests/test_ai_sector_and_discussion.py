import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_copy_contract import ai_quote_only_middle_of_list, ai_quote_only_discussion
from collect_government_news import validate_ai_announcement_output, ModelOutputError
from government_reviews import load_confirmed_corrections


class AiEvidence(unittest.TestCase):
    def test_inadequate_quotes(self):
        pins = json.loads((ROOT / 'data/government_corrections.d/2026-12-29-sector-and-discussion.json').read_text())
        self.assertEqual(len(pins), 2)
        load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        for pin in pins:
            result = dict(pin['ai_announcement_before'], substantive=True)
            reason = ('only_discussion' if pin.get('ai_discussion_only_exclusion')
                      else 'only_broad_list')
            with self.assertRaisesRegex(ModelOutputError, reason):
                validate_ai_announcement_output(result['evidence_quote'], result)

    def test_concrete_actions(self):
        for quote in (
            'The lawmakers reviewed a draft AI law.',
            'The two countries will deepen cooperation in areas including energy, AI and minerals by funding three AI labs.',
            'AI featured in discussions and resolutions requiring bias testing.',
        ):
            self.assertFalse(ai_quote_only_discussion(quote))
            self.assertFalse(ai_quote_only_middle_of_list(quote))


if __name__ == '__main__':
    unittest.main()
