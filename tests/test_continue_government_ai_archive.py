import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from continue_government_ai_archive import continuation_needed


class AIArchiveContinuationTests(unittest.TestCase):
    def test_continues_only_with_unattempted_work_and_proven_progress(self):
        self.assertTrue(continuation_needed({'review': {
            'ai_announcement_archive_unattempted': 42,
            'ai_announcement_reviewed_this_run': 20}}))
        self.assertFalse(continuation_needed({'review': {
            'ai_announcement_archive_unattempted': 0,
            'ai_announcement_reviewed_this_run': 20}}))
        self.assertFalse(continuation_needed({'review': {
            'ai_announcement_archive_unattempted': 42,
            'ai_announcement_reviewed_this_run': 0}}))


if __name__ == '__main__':
    unittest.main()
