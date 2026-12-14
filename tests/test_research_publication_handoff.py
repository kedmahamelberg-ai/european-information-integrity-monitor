"""The saved W50 refresh must request a full site build exactly once."""

import json
import unittest
from pathlib import Path

from scripts.dispatch_research_publication import dispatch

ROOT = Path(__file__).resolve().parents[1]


class Response:
    def __init__(self, status=204):
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


class ResearchPublicationTests(unittest.TestCase):
    def test_exact_full_dispatch_after_changed_ids(self):
        requests = []

        def opener(request, timeout):
            requests.append((request, timeout))
            return Response()

        self.assertTrue(dispatch("owner/repo", "test-token", "video-id", opener))
        self.assertEqual(len(requests), 1)
        request, timeout = requests[0]
        self.assertEqual(request.full_url,
                         "https://api.github.com/repos/owner/repo/actions/workflows/site.yml/dispatches")
        self.assertEqual(json.loads(request.data),
                         {"ref": "main", "inputs": {"publication_mode": "full"}})
        self.assertEqual(timeout, 20)

    def test_empty_refresh_does_not_dispatch(self):
        self.assertFalse(dispatch("", "", "  ",
                                  lambda *_args, **_kwargs: self.fail("unexpected dispatch")))

    def test_dispatch_failure_fails_refresh(self):
        with self.assertRaisesRegex(RuntimeError, "HTTP 403"):
            dispatch("owner/repo", "test-token", "video-id",
                     lambda *_args, **_kwargs: Response(403))

    def test_workflow_uses_one_explicit_publication_handoff(self):
        refresh = (ROOT / ".github/workflows/comment-refresh.yml").read_text()
        site = (ROOT / ".github/workflows/site.yml").read_text()
        self.assertIn("actions: write", refresh)
        self.assertIn("python scripts/dispatch_research_publication.py", refresh)
        self.assertLess(refresh.index("python -m eiim.hybrid"),
                        refresh.index("python scripts/dispatch_research_publication.py"))
        self.assertNotIn('"Refresh comments under corrected minimum",', site)


if __name__ == "__main__":
    unittest.main()
