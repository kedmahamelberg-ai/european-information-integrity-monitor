"""Extend the Estonian cabinet RSS window using its public Drupal sitemap."""
import datetime as dt
import json
import re
import time
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from urllib.parse import urlsplit

INDEX = 'https://www.valitsus.ee/sitemap.xml'
NS = '{http://www.sitemaps.org/schemas/sitemap/0.9}'
# The December 31 collector received HTTP 429 on shard 11 at 1.5-second spacing.
ARCHIVE_REQUEST_INTERVAL_SECONDS = 10


def official_path(url):
    parsed = urlsplit(url)
    if parsed.scheme != 'https' or parsed.netloc not in {'valitsus.ee', 'www.valitsus.ee'} or parsed.fragment:
        raise ValueError('Unexpected Estonian sitemap host')
    return parsed.path


class ArticleMetadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title = self.canonical = self.guid = ''
        self.settings = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == 'meta' and values.get('property') == 'og:title':
            self.title = values.get('content', '').strip()
        if tag == 'link' and values.get('rel') == 'canonical':
            self.canonical = values.get('href', '')
        if tag == 'script':
            self.settings = values.get('data-drupal-selector') == 'drupal-settings-json'

    def handle_data(self, data):
        if self.settings:
            path = json.loads(data)['path']
            node = re.fullmatch(r'node/([1-9][0-9]*)', path['currentPath'])
            if node and path['currentLanguage'] == 'et':
                self.guid = node[1]

    def handle_endtag(self, tag):
        if tag == 'script':
            self.settings = False


def older_news(country, start, end, rss_paths, fetch, read_article):
    """Use lastmod only to rule out old pages. Date every candidate from its article."""
    def archive_fetch(url):
        # This fallback can span several sitemap shards. Space requests to the publisher.
        time.sleep(ARCHIVE_REQUEST_INTERVAL_SECONDS)
        return fetch(url)

    final, body = archive_fetch(INDEX)
    if official_path(final) != '/sitemap.xml':
        raise ValueError('Unexpected Estonian sitemap index')
    index = ET.fromstring(body)
    pages = [row.findtext(NS + 'loc', '') for row in index.findall(NS + 'sitemap')]
    if index.tag != NS + 'sitemapindex' or not 1 <= len(pages) <= 32:
        raise ValueError('Incomplete Estonian sitemap index')
    recent = {}
    seen = set()
    for number, page in enumerate(pages, 1):
        if official_path(page) != '/sitemap.xml' or urlsplit(page).query != f'page={number}':
            raise ValueError('Unexpected Estonian sitemap pagination')
        final, body = archive_fetch(page)
        if official_path(final) != '/sitemap.xml' or urlsplit(final).query != urlsplit(page).query:
            raise ValueError('Estonian sitemap page redirected')
        entries = ET.fromstring(body)
        if entries.tag != NS + 'urlset' or not entries.findall(NS + 'url'):
            raise ValueError('Empty Estonian sitemap page')
        for row in entries.findall(NS + 'url'):
            url = row.findtext(NS + 'loc', '')
            path = official_path(url)
            if not path.startswith('/uudised/'):
                continue
            if path in seen or urlsplit(url).query:
                raise ValueError('Ambiguous Estonian news URL')
            seen.add(path)
            modified = dt.datetime.fromisoformat(row.findtext(NS + 'lastmod', ''))
            if modified.tzinfo is None:
                raise ValueError('Undated Estonian sitemap entry')
            if modified >= start and path not in rss_paths:
                recent[path] = url
    if not rss_paths.issubset(seen) or len(recent) > 64:
        raise ValueError('Estonian sitemap overlap or article limit failed')
    result = []
    for path, url in recent.items():
        final, body = archive_fetch(url)
        if official_path(final) != path:
            raise ValueError('Unverified Estonian article redirect')
        published, _ = read_article(body)
        if not start <= published <= end:
            continue
        meta = ArticleMetadata()
        meta.feed(body.decode('utf-8'))
        if not meta.title or not meta.guid or official_path(meta.canonical) != path:
            raise ValueError('Unverified Estonian article identity')
        result.append(dict(country=country['name'], country_code='EE', url=meta.canonical,
                           title=meta.title, estonia_rss_id=meta.guid,
                           published_at=published.isoformat(), text=''))
    return result
