"""Runner-route failures do not change source identity, TLS or model routing."""
import datetime as dt
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import collect_government_news as c

ARCHIVE = 'https://www.gov.me/vijesti?page=1&sort=published_at&tags=239'
ARTICLE = 'https://www.gov.me/clanak/official-cabinet-statement'
PROXY = 'socks5h://127.0.0.1:40000'


class MontenegroSourceRouteTests(unittest.TestCase):
    def setUp(self):
        for name in ['fetch', 'fetch_archive_with_route_fallback']:
            reader = patch.object(c, name, side_effect=TimeoutError('original runner route failed'))
            self.addCleanup(reader.stop)
            reader.start()

    def test_a_working_original_route_remains_first_even_with_the_proxy_configured(self):
        with patch.dict(os.environ, MALTA_WARP_PROXY=PROXY), patch.object(c, 'fetch', return_value=(ARTICLE, b'original source')) as direct, patch.object(c.subprocess, 'run') as proxy:
            self.assertEqual(c.fetch_montenegro_html(ARTICLE), (ARTICLE, b'original source'))
            direct.assert_called_once_with(ARTICLE, timeout=20)
            proxy.assert_not_called()

    def test_destination_handshake_failure_has_one_local_ipv4_dns_attempt(self):
        failed = SimpleNamespace(returncode=97, stdout=b'\n000', stderr=b'cannot complete SOCKS5 connection (4)')
        valid = SimpleNamespace(returncode=0, stdout=b'<html>official source</html>\n200', stderr=b'')
        with patch.dict(os.environ, MALTA_WARP_PROXY=PROXY), patch.object(c.subprocess, 'run', side_effect=[failed, valid]) as run:
            self.assertEqual(c.fetch_montenegro_html(ARTICLE), (ARTICLE, b'<html>official source</html>'))
            self.assertEqual(run.call_count, 2)
            second = run.call_args.args[0]
            self.assertIn('-4', second)
            self.assertEqual(second[second.index('--proxy') + 1], 'socks5://127.0.0.1:40000')
            self.assertEqual(second[-1], ARTICLE)
            self.assertNotIn('-k', second)

    def test_http_denials_and_other_direct_failures_are_not_routed_around(self):
        import urllib.error
        for error in [urllib.error.HTTPError(ARTICLE, 403, 'Forbidden', {}, None),
                      RuntimeError('source identity changed')]:
            with patch.dict(os.environ, MALTA_WARP_PROXY=PROXY), patch.object(c, 'fetch', side_effect=error), patch.object(c.subprocess, 'run') as proxy:
                with self.assertRaises(type(error)): c.fetch_montenegro_html(ARTICLE)
                proxy.assert_not_called()

    def test_exact_official_requests_use_only_the_local_verified_source_proxy(self):
        response = SimpleNamespace(returncode=0, stdout=b'<html>official source</html>\n200', stderr=b'')
        with patch.dict(os.environ, MALTA_WARP_PROXY=PROXY), patch.object(c.subprocess, 'run', return_value=response) as run:
            for url, archive in [(ARCHIVE, True), (ARTICLE, False)]:
                self.assertEqual(c.fetch_montenegro_html(url, archive=archive), (url, b'<html>official source</html>'))
                command = run.call_args.args[0]
                self.assertEqual(command[-1], url)
                self.assertEqual(command[command.index('--proxy') + 1], PROXY)
                self.assertEqual(command[command.index('--max-filesize') + 1], '2000000')
                self.assertEqual(run.call_args.kwargs['timeout'], 22)
                for forbidden in ['-k', '--insecure', '-L', '--location', '--retry-all-errors']:
                    self.assertNotIn(forbidden, command)

    def test_unconfigured_proxy_preserves_the_original_archive_and_article_readers(self):
        with patch.dict(os.environ, MALTA_WARP_PROXY=''), patch.object(c, 'fetch_archive_with_route_fallback', return_value=(ARCHIVE, b'archive')) as archive, patch.object(c, 'fetch', return_value=(ARTICLE, b'article')) as article:
            self.assertEqual(c.fetch_montenegro_html(ARCHIVE, archive=True), (ARCHIVE, b'archive'))
            self.assertEqual(c.fetch_montenegro_html(ARTICLE), (ARTICLE, b'article'))
            archive.assert_called_once_with(ARCHIVE, timeout=20)
            article.assert_called_once_with(ARTICLE, timeout=20)

    def test_other_hosts_paths_or_nonlocal_proxies_are_rejected_before_io(self):
        with patch.dict(os.environ, MALTA_WARP_PROXY=PROXY), patch.object(c.subprocess, 'run') as run:
            for url in ['http://www.gov.me/clanak/test', 'https://www.gov.me.evil.test/clanak/test',
                        'https://user@www.gov.me/clanak/test', 'https://www.gov.me/download/test',
                        'https://www.gov.me:443/clanak/test', ARTICLE + '#fragment']:
                with self.assertRaises(RuntimeError): c.fetch_montenegro_html(url)
            run.assert_not_called()
        for proxy in ['socks5h://example.com:40000', 'socks5h://127.0.0.1:9999',
                      PROXY + '/path', 'socks5h://user:pass@127.0.0.1:40000']:
            with patch.dict(os.environ, MALTA_WARP_PROXY=proxy), patch.object(c.subprocess, 'run') as run:
                with self.assertRaises(RuntimeError): c.fetch_montenegro_html(ARTICLE)
                run.assert_not_called()

    def test_failed_partial_redirected_or_oversized_sources_never_become_source_text(self):
        for response in [SimpleNamespace(returncode=28, stdout=b'', stderr=b'timed out'),
                         SimpleNamespace(returncode=0, stdout=b'<html>redirect</html>\n302', stderr=b''),
                         SimpleNamespace(returncode=0, stdout=b'<html>partial</html>\n206', stderr=b''),
                         SimpleNamespace(returncode=0, stdout=b'not HTML\n200', stderr=b''),
                         SimpleNamespace(returncode=0, stdout=b'<html>' + b'x' * 2_000_000 + b'\n200', stderr=b'')]:
            with patch.dict(os.environ, MALTA_WARP_PROXY=PROXY), patch.object(c.subprocess, 'run', return_value=response) as run:
                with self.assertRaises(RuntimeError) as error: c.fetch_montenegro_html(ARTICLE)
                if response.stdout.endswith(b'302'):
                    self.assertIn('HTTP 302, curl 0', str(error.exception))
                self.assertEqual(run.call_count, 1)

    def test_both_discovery_and_complete_article_use_the_same_source_route(self):
        markup = ('<html><app-search-item><h3>Saopštenje o odlukama Vlade</h3>'
                  '<a href="/clanak/official-cabinet-statement">Read</a>'
                  '<time>7.12.2026.</time></app-search-item>'
                  '<app-search-item><h3>Saopštenje older</h3><a href="/clanak/older">Read</a>'
                  '<time>5.12.2026.</time></app-search-item></html>')
        start = dt.datetime(2026, 12, 6, 14, tzinfo=dt.timezone.utc)
        end = dt.datetime(2026, 12, 7, 21, 23, tzinfo=dt.timezone.utc)
        with patch.object(c, 'fetch_montenegro_html', return_value=(ARCHIVE, markup.encode())) as route:
            rows, _ = c.discover_montenegro({'name': 'Montenegro', 'url': ARCHIVE}, start, end)
            route.assert_called_once_with(ARCHIVE, archive=True)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['published_date'], '2026-12-07')
        full = b'<html><div class="ui-article">The complete cabinet source contains all the official decisions.</div></html>'
        with patch.object(c, 'fetch_montenegro_html', return_value=(ARTICLE, full)) as route:
            self.assertIn('all the official decisions', c.article_text(rows[0]))
            route.assert_called_once_with(ARTICLE)

    def test_actual_workflow_enables_me_and_mt_but_not_unrelated_or_classify_only_runs(self):
        workflow = (ROOT / '.github/workflows/government-news.yml').read_text()
        code = re.search(r'          enabled=true\n(.*?)echo "enabled=\$enabled" >> "\$GITHUB_OUTPUT"', workflow, re.S)[0]
        for countries, mode, classify_only, expected in [('', 'collect', '', True), ('ME', 'collect', '', True),
                ('MT', 'collect', '', True), ('ME,NL', 'collect', '', True), ('NL', 'collect', '', False),
                ('ME', 'classify-only', '', False), ('ME', 'collect', 'true', False)]:
            with tempfile.TemporaryDirectory() as folder:
                out = Path(folder) / 'output'
                env = {**os.environ, 'COLLECTION_COUNTRIES': countries, 'DAILY_MODE': mode,
                       'CLASSIFY_ONLY': classify_only, 'GITHUB_OUTPUT': str(out)}
                subprocess.run(['bash', '-e', '-c', code], env=env, check=True, capture_output=True)
                self.assertEqual(out.read_text().strip(), 'enabled=' + str(expected).lower())
        self.assertIn("vars.MALTA_WARP_TERMS_APPROVED == 'true'", workflow)


if __name__ == '__main__': unittest.main()
