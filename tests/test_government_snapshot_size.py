import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import verify_government_source_coverage as coverage


class SnapshotSizeTest(unittest.TestCase):
    def test_december_growth_and_boundary(self):
        self.assertGreaterEqual(coverage.MAX_SNAPSHOT_BYTES, 25_014_125)
        with patch.object(coverage, "MAX_SNAPSHOT_BYTES", 2):
            self.assertEqual(coverage.read_bounded_snapshot(io.BytesIO(b"{}")), {})
            stream = io.BytesIO(b"{}  ")
            with self.assertRaisesRegex(ValueError, "exceeds"):
                coverage.read_bounded_snapshot(stream)
            self.assertEqual(stream.tell(), 3)
