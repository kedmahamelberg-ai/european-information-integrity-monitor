import io
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import government_snapshot as coverage


class SnapshotSizeTest(unittest.TestCase):
    def test_december_growth_and_boundary(self):
        self.assertGreaterEqual(coverage.MAX_SNAPSHOT_BYTES, 25_014_125)
        with patch.object(coverage, "MAX_SNAPSHOT_BYTES", 2):
            self.assertEqual(coverage.read_bounded_snapshot(io.BytesIO(b"{}")), {})
            stream = io.BytesIO(b"{}  ")
            with self.assertRaisesRegex(ValueError, "exceeds"):
                coverage.read_bounded_snapshot(stream)
            self.assertEqual(stream.tell(), 3)

    def test_build_audit_and_verifier_use_same_reader(self):
        for name in ('audit_government_sources.py', 'build_site.py', 'verify_government_source_coverage.py'):
            source = (Path(__file__).resolve().parents[1] / 'scripts' / name).read_text()
            self.assertIn('from government_snapshot import read_bounded_snapshot', source)
            self.assertIn('read_bounded_snapshot(response)', source)
