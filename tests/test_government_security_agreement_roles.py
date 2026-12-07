"""Security partnership alone is not evidence that its territory is attacked."""
import copy
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import collect_government_news as collector
import government_audit_backfill as backfill
from government_reviews import apply_confirmed_corrections


class SecurityAgreementRoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.review = next(r for r in json.loads((ROOT / "data/government_corrections.json").read_text())
                          if r["id"] == "eda904ede86346a05783")

    def item(self):
        r = self.review
        return {**r["reviewed_identity"], "id": r["id"], "classification_status": "provisional",
                "roles": copy.deepcopy(r["roles_before"]), "topics": ["unchanged_topic"],
                "viewpoints": [{"summary": "unchanged viewpoint"}], "english_summary": "unchanged copy",
                "source_reviewed": False, "human_reviewed": False,
                "ai_announcement": {"status": "unverified", "reason": "previous failure"},
                "ai_announcement_attempt": {"status": "failed", "source": "retained private seed"},
                "translation_checkpoint": {"retained": {"pending": True}}}

    def test_only_unsupported_target_role_is_removed_and_no_other_review_is_certified(self):
        item = self.item()
        original = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([item["id"]], []))
        changed = {k for k in set(item) | set(original) if item.get(k) != original.get(k)}
        self.assertEqual(changed, {"roles", "source_text_sha256", "roles_source_reviewed_sha256"})
        self.assertEqual(item["roles"], [original["roles"][0]])
        self.assertFalse(item["source_reviewed"])
        self.assertFalse(item["human_reviewed"])
        before = copy.deepcopy(item)
        self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([item["id"]], []))
        self.assertEqual(item, before)

    def test_signed_later_source_and_changed_role_sets_stay_held(self):
        for change in ({"human_reviewed": True}, {"source_text_sha256": "later revision"},
                       {"classification_status": "needs_review"}, {"published_at": "later date"},
                       {"roles": []}, {"roles": [{"entity": "different decision"}]}):
            item = {**self.item(), **change}
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [self.review]), ([], [item["id"]]))
            self.assertEqual(item, before)

    def test_role_removal_cannot_rewrite_insert_or_promote_other_fields(self):
        for change in ({"topics": []}, {"english_summary": "different copy"}, {"roles_only": "yes"},
                       {"remove_role_indexes": [True]}, {"remove_role_indexes": [1, 1]},
                       {"remove_role_indexes": [99]}, {"roles": [{"entity": "invented"}]},
                       {"reviewed_source_text": "changed evidence"}, {"review_scope": ["roles", "topics"]}):
            item = self.item()
            before = copy.deepcopy(item)
            self.assertEqual(apply_confirmed_corrections([item], [{**self.review, **change}]), ([], [item["id"]]))
            self.assertEqual(item, before)

    def test_bare_security_control_transfer_is_held_but_real_hostility_is_preserved(self):
        role = copy.deepcopy(self.review["roles_before"][1])
        self.assertTrue(collector.role_rationale_conflicts({"roles": [role]}))
        for rationale in ("Greenland is threatened with military force unless it transfers security control.",
                          "Greenland is portrayed as subject to a transfer of permanent security control to the United States under an explicit threat of force."):
            self.assertFalse(collector.role_rationale_conflicts({"roles": [{**role, "rationale": rationale}]}))
        self.assertFalse(collector.role_rationale_conflicts({"roles": self.review["roles"]}))
        self.assertTrue(collector.source_contains_quotes(self.review["reviewed_source_text"], {"roles": self.review["roles"]}))

    def test_guidance_preserves_source_claims_and_pinned_audit_policy(self):
        with patch.dict(os.environ, OPENAI_API_KEY="test"), patch.object(
                collector.urllib.request, "urlopen", side_effect=RuntimeError("capture")) as request:
            with self.assertRaisesRegex(RuntimeError, "capture"):
                collector.ask_openai(self.review["reviewed_source_text"])
        prompt = json.loads(request.call_args.args[0].data)["input"][0]["content"]
        self.assertIn("A claimed agreement on security control or delegated defence responsibilities", prompt)
        self.assertIn("Cite an actual hostile act against that named actor for under_pressure", prompt)
        profile = json.loads((ROOT / "config/government_source_audit_backfill.json").read_text())
        self.assertEqual(backfill.policy_hash(), profile["policy_sha256"])
