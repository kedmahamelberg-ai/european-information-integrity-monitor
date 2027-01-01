import datetime as dt
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as gov
from estonia_news_archive import INDEX

ROOT = 'https://valitsus.ee'
NS = 'http://www.sitemaps.org/schemas/sitemap/0.9'
RSS = 'https://www.valitsus.ee/rss-feeds/rss.xml'
START = dt.datetime.fromisoformat('2026-10-01T00:00:00+00:00')
END = dt.datetime.fromisoformat('2026-12-30T00:00:00+00:00')
SOURCE = dict(iso2='EE', name='Estonia', url=ROOT)


def page(slug, day, node):
    url = ROOT + '/uudised/' + slug
    text = ('<html><meta property="og:title" content="Original title">'
            f'<link rel="canonical" href="{url}"><script data-drupal-selector="drupal-settings-json">'
            '{"path":{"currentPath":"node/' + node + '","currentLanguage":"et"}}</script>'
            f'<p class="vp-date">{day} | 12:00</p>'
            '<div id="block-mainpagecontent">This original government article has enough text for validation.</div></html>')
    return text.encode()


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.map_url = ROOT + '/sitemap.xml?page=1'
        def row(slug):
            return f'<url><loc>{ROOT}/uudised/{slug}</loc><lastmod>2026-12-28T10:00:00Z</lastmod></url>'
        self.bodies = {
            RSS: (f'<rss><channel><item><title>Recent</title><link>{ROOT}/uudised/recent</link>'
                  '<pubDate>Mon, 28 Dec 2026 10:00:00 GMT</pubDate>'
                  '<guid>101 at https://www.valitsus.ee/</guid></item></channel></rss>').encode(),
            INDEX: f'<sitemapindex xmlns="{NS}"><sitemap><loc>{self.map_url}</loc></sitemap></sitemapindex>'.encode(),
            self.map_url: (f'<urlset xmlns="{NS}">'+''.join(row(s) for s in ('recent','older','updated'))+'</urlset>').encode(),
            ROOT + '/uudised/older': page('older','02.10.2026','99'),
            ROOT + '/uudised/updated': page('updated','01.01.2020','55'),
        }

    def discover(self):
        def fetch(url, **options):
            return url, self.bodies[url]
        with patch.object(gov, 'fetch', side_effect=fetch), patch('estonia_news_archive.time.sleep'):
            return gov.discover_estonia(SOURCE, START, END)[0]

    def test_paces_index_shards_and_originals_after_the_rss_request(self):
        elapsed = 0
        requests = []

        def advance(seconds):
            nonlocal elapsed
            elapsed += seconds

        def fetch(url, **options):
            requests.append((url, elapsed))
            return url, self.bodies[url]

        with patch.object(gov, 'fetch', side_effect=fetch), patch('estonia_news_archive.time.sleep', side_effect=advance):
            gov.discover_estonia(SOURCE, START, END)

        self.assertEqual([url for url, _ in requests], [RSS, INDEX, self.map_url,
                                                       ROOT + '/uudised/older', ROOT + '/uudised/updated'])
        for previous, following in zip(requests, requests[1:]):
            self.assertGreaterEqual(following[1] - previous[1], 10)

    def test_sitemap_extends_the_feed_using_publication_not_modification(self):
        rows = self.discover()
        self.assertEqual([x['estonia_rss_id'] for x in rows], ['101', '99'])
        self.assertEqual(rows[1]['published_at'], '2026-10-02T09:00:00+00:00')
        self.assertEqual(rows[1]['url'], ROOT+'/uudised/older')

    def test_incomplete_overlap_or_duplicate_identity_preserves_partial_hold(self):
        self.bodies[self.map_url] = self.bodies[self.map_url].replace(b'/recent', b'/different')
        with self.assertRaises(gov.EstoniaWindowGap) as exc:
            self.discover()
        self.assertEqual([x['estonia_rss_id'] for x in exc.exception.entries], ['101'])
        self.bodies[self.map_url] = self.bodies[self.map_url].replace(b'/different', b'/recent')
        self.bodies[ROOT+'/uudised/older'] = page('older','02.10.2026','101')
        with self.assertRaises(gov.EstoniaWindowGap):
            self.discover()

    def test_archive_failure_records_stage_and_status_while_holding_the_window(self):
        import urllib.error
        for url, stage, failure, status in [
                (self.map_url, 'sitemap page 1', TimeoutError(), None),
                (ROOT + '/uudised/older', 'original article',
                 urllib.error.HTTPError('https://example.invalid/private', 429, 'rate limited', {}, None), 429)]:
            with self.subTest(stage=stage):
                def fetch(address, **options):
                    if address == url:
                        self.assertFalse(options['retry_rate_limit'])
                        raise failure
                    return address, self.bodies[address]

                with patch.object(gov, 'fetch', side_effect=fetch), patch('estonia_news_archive.time.sleep'):
                    with self.assertRaises(gov.EstoniaWindowGap) as caught:
                        gov.discover_estonia(SOURCE, START, END)
                gap = caught.exception
                report = gov.source_failure_diagnostic(gap)
                self.assertEqual(report['error_category'], 'archive_window_incomplete')
                self.assertEqual((report['archive_stage'], report['http_status']), (stage, status))
                self.assertIn(stage, str(gap))
                self.assertNotIn('private', str(gap))
                self.assertEqual([row['estonia_rss_id'] for row in gap.entries], ['101'])

    def test_publisher_rate_limit_keeps_verified_rss_without_retry(self):
        import urllib.error
        error = urllib.error.HTTPError(INDEX, 429, 'Too Many Requests', {}, None)
        with patch.object(gov, '_fetch_once', side_effect=error) as request:
            with self.assertRaises(urllib.error.HTTPError):
                gov.fetch(INDEX, retry_rate_limit=False)
            self.assertEqual(request.call_count, 1)
