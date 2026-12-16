import unittest
from datetime import datetime, timezone

from eiim.core import weekly_window
from scripts.research_collection_gate import backstop_due, collection_due, same_week_runs


class ResearchCollectionGateTest(unittest.TestCase):
    def setUp(self):
        self.sunday = datetime(2026, 12, 13, 6, 36, tzinfo=timezone.utc)
        self.window = weekly_window(self.sunday)
        self.assertEqual(self.window["id"], "2026-W50")

    def test_external_hourly_wake_is_due_only_after_seven_local(self):
        self.assertTrue(backstop_due(self.sunday, False, [], self.window))
        self.assertFalse(backstop_due(datetime(2026, 12, 13, 5, 59, tzinfo=timezone.utc), False, [], self.window))
        self.assertFalse(backstop_due(datetime(2026, 12, 14, 6, 36, tzinfo=timezone.utc), False, [], self.window))

    def test_saved_batch_or_any_run_blocks_automatic_retry(self):
        current = {"id": 12, "event": "workflow_dispatch", "created_at": "2026-12-13T06:35:00Z"}
        old = {"id": 10, "event": "schedule", "created_at": "2026-12-06T04:14:46Z"}
        self.assertEqual(same_week_runs([old, current], self.window), [current])
        self.assertFalse(backstop_due(self.sunday, True, [], self.window))
        self.assertFalse(backstop_due(self.sunday, False, [current], self.window))
        self.assertTrue(collection_due(False, [old, current], self.window, "12"))
        self.assertFalse(collection_due(False, [current, {**current, "id": 13}], self.window, "12"))
        self.assertFalse(collection_due(True, [current], self.window, "12"))

    def test_explicit_reviewed_resume_is_separate_from_automatic_entry(self):
        self.assertTrue(collection_due(True, [], self.window, "12", resume_existing=True))
        running = {"id": 13, "event": "workflow_dispatch",
                   "created_at": "2026-12-13T06:35:00Z", "status": "in_progress"}
        self.assertFalse(collection_due(True, [running], self.window, "12", resume_existing=True))

    def test_dst_summer_local_wake(self):
        summer = datetime(2026, 6, 14, 5, 36, tzinfo=timezone.utc)
        self.assertTrue(backstop_due(summer, False, [], weekly_window(summer)))


if __name__ == "__main__":
    unittest.main()
