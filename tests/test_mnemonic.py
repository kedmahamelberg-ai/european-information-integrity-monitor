import copy
import unittest
from unittest.mock import patch

from eiim import mnemonic as m
from eiim.core import ROOT


def example(quote="France", why="France occurs three times."):
    return dict(category=m.CATEGORY, status="present", rationale=why,
                evidence=dict(source_id="transcript:0", quote=quote))


class CueTests(unittest.TestCase):
    def test_prompts(self):
        for version in ("1.7", "1.8"):
            text = (ROOT / f"prompts/hybrid-framing-{version}.txt").read_text()
            self.assertIn("distinctive expression", text)
            self.assertNotIn("repeated at least three times", text)
            self.assertNotIn("evidence of repetition, slogan", text)

    def test_ordinary_repetition_is_not_a_cue(self):
        for text in ("France", "NATO", "European Union", "[Music]"):
            item = example(text, "The name is mentioned three times")
            m.guard(item, {"sections": [{"id": "transcript:0", "text": text}]})
            self.assertEqual(item["status"], m.NEGATIVE)
            self.assertFalse(item["evidence"]["quote"])
        x = example("United States", "slogan | United States | United States | Links the country with its national identity")
        self.assertFalse(m.supported(x))
        chant = "European Union European Union European Union"
        self.assertFalse(m.supported(example(chant, f"refrain | {chant} | Europe | Links the institution to its European identity")))

    def test_complete_and_partial(self):
        item = example()
        m.guard(item, {"transcript_truncated": True})
        self.assertEqual(item["status"], m.UNKNOWN)
        for why in ("It sounds memorable", "slogan | Fake slogan | water | Links this phrase to saving water"):
            item = example("Every drop counts", why)
            m.guard(item, {"sections": [{"id": "transcript:0", "text": "Every drop counts"}]})
            self.assertEqual(item["status"], m.UNKNOWN)
        item = example("Every drop counts", "slogan | Every drop counts | water | Links individual drops to water conservation")
        m.guard(item, {"transcript_truncated": True})
        self.assertEqual(item["status"], "present")

    def test_pinned_projection_preserves_input_and_unrelated_fields(self):
        item = example()
        other = dict(item, category="comparative")
        row = dict(batch_id="week", video_id="v", payload=dict(
            classified_at="date", label=dict(execution=[item, other], comments=["unchanged"])))
        before = copy.deepcopy(row)
        with patch.object(m, "rulings", return_value={m.fingerprint(row, item): "text"}):
            y = m.project(row, lambda: {})
            self.assertEqual(y["payload"]["label"]["execution"][0]["status"], m.NEGATIVE)
            self.assertEqual(y["payload"]["label"]["execution"][1], other)
            self.assertEqual(y["payload"]["label"]["comments"], ["unchanged"])
            self.assertIs(m.project(y, lambda: {}), y)
            self.assertEqual(row, before)
            row["payload"]["human_validated"] = True
            self.assertIs(m.project(row, lambda: {}), row)
            row["payload"]["human_validated"] = False
            item["rationale"] = "New assessment"
            self.assertIs(m.project(row, lambda: {}), row)

    def test_association_can_link_two_numbers_or_bookend_a_story(self):
        for quote, reason in [
            ("Nine reasons for nine years", "memory aid | Nine reasons for nine years | ranking | The list length links the reasons to the duration of the ranking"),
            ("Portugal kept saying no", "wordplay | Portugal kept saying no | independence | The closing refusal recalls the opening refusal to join Spain"),
        ]:
            self.assertTrue(m.supported(example(quote, reason)))
        self.assertEqual(sum(r[0] == "nine" for r in m.rulings().values()), 3)
        self.assertEqual(sum(r[0] == "callback" for r in m.rulings().values()), 1)

    def test_ledger(self):
        self.assertEqual(len(m.rulings()), 1006)
        for rule in m.rulings().values():
            if isinstance(rule, list):
                reason, start, end, checksum = rule
                self.assertIn(reason, m.REASONS)
                self.assertTrue(0 <= start < end)
                self.assertEqual(len(checksum), 64)
            else:
                self.assertIn(rule, ("limited", "text"))
