import copy
import json
from pathlib import Path
import unittest

from government_reviews import apply_confirmed_corrections, load_confirmed_corrections
from collect_government_news import validate_ai_announcement_output, ModelOutputError
from government_copy_contract import ai_context_only


class SectorAliases(unittest.TestCase):
    def test_exact_agent_projections(self):
        path = Path(__file__)
        cs = load_confirmed_corrections(path.parents[1] / "data/government_corrections.json")
        for j, x in json.loads(path.with_name("fixture_sector_aliases.json").read_text()).items():
            step = next(c for c in cs if c["id"] == j)
            body = step["reviewed_source_text"]
            with self.assertRaisesRegex(ModelOutputError, "ai_announcement_only_context"):
                validate_ai_announcement_output(body, dict(x["ai_announcement"], substantive=True))
            for public in (False, True):
                row = copy.deepcopy(x)
                for _ in range(2):
                    self.assertEqual(apply_confirmed_corrections([row], [step], public=public), ([j], []))
                    self.assertEqual(row["ai_announcement"]["status"], "excluded")
                    self.assertEqual(row["topics"], x["topics"])
                    for part in [row, *row["viewpoints"]]:
                        self.assertIn(part["evidence_quote"], body)
                for change in (dict(human_reviewed=True), dict(ai_announcement={}), dict(source_text_sha256="changed")):
                    held = dict(x, **change)
                    self.assertEqual(apply_confirmed_corrections([held], [step], public=public), ([], [j]))

    def test_real_measure(self):
        self.assertFalse(ai_context_only("They will boost cooperation in areas including green development "
                                         "and artificial intelligence (AI) by opening a robotics lab."))
