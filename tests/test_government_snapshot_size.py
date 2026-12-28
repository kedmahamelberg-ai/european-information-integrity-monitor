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
        for name in ('audit_government_sources.py', 'verify_government_source_coverage.py'):
            source = (Path(__file__).resolve().parents[1] / 'scripts' / name).read_text()
            self.assertIn('from government_snapshot import read_bounded_snapshot', source)
            self.assertIn('read_bounded_snapshot(response)', source)

        build = (Path(__file__).resolve().parents[1] / 'scripts/build_site.py').read_text()
        self.assertIn('published = fetch_public_snapshot(request)', build)

    @patch('government_snapshot.time.sleep')
    @patch('government_snapshot.urllib.request.urlopen')
    def test_timeout_on_open_or_read(self, get, sleep):
        request = coverage.urllib.request.Request('https://example.org/data')
        class Slow(io.BytesIO):
            def read(self, size):
                raise TimeoutError()
        for first in (TimeoutError(), coverage.urllib.error.URLError(TimeoutError()), Slow()):
            get.reset_mock()
            get.side_effect = [first, io.BytesIO(b'{"items":[]}')]
            self.assertEqual(coverage.fetch_public_snapshot(request), {'items': []})
            self.assertEqual([c.kwargs['timeout'] for c in get.call_args_list], [20, 45])
        self.assertTrue(first.closed)
        get.reset_mock()
        get.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            coverage.fetch_public_snapshot(request)
        self.assertEqual(get.call_count, 2)

    @patch('government_snapshot.urllib.request.urlopen')
    def test_no_retry_for_denial_invalid_or_oversize(self, get):
        request = coverage.urllib.request.Request('https://example.org/data')
        for first, error in [
            (coverage.urllib.error.HTTPError(request.full_url, 403, 'Denied', {}, None),
             coverage.urllib.error.HTTPError),
            (io.BytesIO(b'!'), ValueError), (io.BytesIO(b'{} '), ValueError)
        ]:
            get.reset_mock()
            get.side_effect = [first]
            with patch.object(coverage, 'MAX_SNAPSHOT_BYTES', 2), self.assertRaises(error):
                coverage.fetch_public_snapshot(request)
            get.assert_called_once()

    @patch('government_snapshot.time.sleep')
    @patch('government_snapshot.urllib.request.urlopen')
    def test_preserved_assets_retry_timeout_without_reencoding(self, get, sleep):
        for name, limit, timeout in [('data.json', 10_000_001, 30), ('cameras.json', 1_000_001, 20)]:
            request = coverage.urllib.request.Request('https://example.org/' + name)
            raw = b'{ "videos": [] }\n'
            get.reset_mock()
            get.side_effect = [TimeoutError(), io.BytesIO(raw)]
            payload = coverage.fetch_public_snapshot(
                request, reader=lambda response: response.read(limit), first_timeout=timeout)
            self.assertEqual(payload, raw)
            self.assertEqual([c.kwargs['timeout'] for c in get.call_args_list], [timeout, 45])
            self.assertTrue(all(c.args[0] is request for c in get.call_args_list))
