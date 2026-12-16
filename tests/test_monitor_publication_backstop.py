"""The site backstop publishes only a successful, stale main revision."""

import datetime as dt
import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import ensure_monitor_publication as backstop


NOW = dt.datetime(2026, 12, 12, 18, 30, tzinfo=dt.timezone.utc)
BRANCH = {"commit": {"sha": "new-main", "commit": {
    "committer": {"date": "2026-12-12T18:00:00Z"}}}}
PUBLISHED = {"id": 12, "head_branch": "main", "head_sha": "old-main",
             "status": "completed", "conclusion": "success",
             "created_at": "2026-12-12T17:00:00Z"}


class MonitorPublicationBackstopTests(unittest.TestCase):
    def test_only_old_successful_revision_dispatches(self):
        self.assertEqual(backstop.decide_publication(BRANCH, [PUBLISHED], NOW)[0],
                         "dispatch")
        current = {**PUBLISHED, "head_sha": "new-main"}
        self.assertEqual(backstop.decide_publication(BRANCH, [current], NOW)[0],
                         "current")

    def test_queued_or_failed_site_run_never_retries(self):
        for state in ("queued", "in_progress", "waiting"):
            with self.subTest(state=state):
                active = {**PUBLISHED, "status": state, "conclusion": None}
                self.assertEqual(backstop.decide_publication(
                    BRANCH, [active, PUBLISHED], NOW)[0], "wait")
        failed = {**PUBLISHED, "id": 13, "conclusion": "failure",
                  "created_at": "2026-12-12T18:00:00Z"}
        self.assertEqual(backstop.decide_publication(
            BRANCH, [failed, PUBLISHED], NOW)[0], "hold")

    def test_skipped_site_trigger_does_not_mask_last_real_result(self):
        skipped = {**PUBLISHED, "id": 14, "conclusion": "skipped",
                   "created_at": "2026-12-12T18:10:00Z"}
        self.assertEqual(backstop.decide_publication(
            BRANCH, [skipped, PUBLISHED], NOW)[0], "dispatch")
        failed = {**PUBLISHED, "id": 13, "conclusion": "failure",
                  "created_at": "2026-12-12T18:00:00Z"}
        self.assertEqual(backstop.decide_publication(
            BRANCH, [skipped, failed, PUBLISHED], NOW)[0], "hold")

    def test_refresh_installs_declared_dependencies_before_full_tests(self):
        workflow = (ROOT / ".github/workflows/comment-refresh.yml").read_text()
        self.assertIn("pip install '.[live,government]'", workflow)
        self.assertLess(workflow.index("pip install '.[live,government]'"),
                        workflow.index("python -m unittest discover -s tests -q"))

    def test_recent_merge_and_missing_history_wait_or_hold(self):
        recent = {"commit": {"sha": "new-main", "commit": {
            "committer": {"date": "2026-12-12T18:25:00Z"}}}}
        self.assertEqual(backstop.decide_publication(recent, [PUBLISHED], NOW)[0],
                         "wait")
        self.assertEqual(backstop.decide_publication(BRANCH, [], NOW)[0],
                         "hold")

    def test_dispatch_is_site_only_and_exactly_once(self):
        calls = []

        def fake_request(repo, token, endpoint, payload=None):
            calls.append((endpoint, payload))
            if endpoint == "branches/main":
                return BRANCH
            if endpoint.startswith("actions/workflows/site.yml/runs"):
                return {"workflow_runs": [PUBLISHED]}
            return None

        env = {"GITHUB_REPOSITORY":
               "kedmahamelberg-ai/european-information-integrity-monitor",
               "GH_TOKEN": "test-token"}
        with patch.dict(os.environ, env), patch.object(backstop, "github_request",
                                                    side_effect=fake_request):
            self.assertEqual(backstop.main(), 0)
        self.assertEqual(calls[-1],
                         ("actions/workflows/site.yml/dispatches",
                          {"ref": "main", "inputs": {
                              "publication_mode": "government-only"}}))
        self.assertEqual(len([x for x in calls if x[0].endswith("/dispatches")]), 1)

    def test_workflow_uses_successful_saved_checkpoint_and_bounded_mode(self):
        backstop_yaml = (ROOT / ".github/workflows/site-publication-backstop.yml").read_text()
        site_yaml = (ROOT / ".github/workflows/site.yml").read_text()
        self.assertIn('workflows: ["Continue saved government classification"]',
                      backstop_yaml)
        self.assertIn("github.event.workflow_run.conclusion == 'success'",
                      backstop_yaml)
        self.assertIn('"government-only" ]; then', site_yaml)
        self.assertIn("python scripts/build_site.py --government-only", site_yaml)


if __name__ == "__main__":
    unittest.main()
