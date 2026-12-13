import unittest
from datetime import datetime, timezone
from scripts.comment_refresh_backstop import due_time, recent_run, research_busy, failed_latest_refresh, REFRESH


class CommentRefreshBackstopTest(unittest.TestCase):
    def test_due_after_evening_with_dst(self):
        self.assertEqual(due_time(datetime(2026, 12, 13, 18, 16, tzinfo=timezone.utc)), datetime(2026, 12, 13, 14, 17, tzinfo=timezone.utc))
        self.assertEqual(due_time(datetime(2026, 12, 13, 19, 17, tzinfo=timezone.utc)), datetime(2026, 12, 13, 18, 17, tzinfo=timezone.utc))
        self.assertIsNone(due_time(datetime(2026, 12, 13, 14, 16, tzinfo=timezone.utc)))
        self.assertEqual(due_time(datetime(2026, 7, 12, 18, 17, tzinfo=timezone.utc)), datetime(2026, 7, 12, 17, 17, tzinfo=timezone.utc))
        self.assertIsNone(due_time(datetime(2026, 12, 15, 20, 0, tzinfo=timezone.utc)))

    def test_due_run_and_busy_pipeline_block_dispatch(self):
        due = datetime(2026, 12, 13, 18, 17, tzinfo=timezone.utc)
        manual = {'path': REFRESH, 'created_at': '2026-12-13T19:24:36Z', 'status': 'in_progress'}
        old = {'path': REFRESH, 'created_at': '2026-12-13T17:33:00Z', 'status': 'completed', 'conclusion': 'success'}
        self.assertFalse(recent_run([old], REFRESH, due))
        self.assertTrue(recent_run([old, manual], REFRESH, due))
        self.assertTrue(research_busy([manual]))
        self.assertFalse(research_busy([old]))

    def test_failed_latest_refresh_requires_review(self):
        start = datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc)
        failed = {'path': REFRESH, 'created_at': '2026-12-13T12:00:00Z', 'status': 'completed', 'conclusion': 'failure'}
        good = {'path': REFRESH, 'created_at': '2026-12-13T17:33:00Z', 'status': 'completed', 'conclusion': 'success'}
        self.assertTrue(failed_latest_refresh([failed], start))
        self.assertFalse(failed_latest_refresh([failed, good], start))

if __name__ == '__main__':
    unittest.main()
