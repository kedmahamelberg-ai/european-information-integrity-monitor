import datetime as dt
from pathlib import Path
import sys
import urllib.error
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_government_news as collector


class AustriaArchiveTests(unittest.TestCase):
    country={'name':'Austria', 'iso2':'AT', 'url':
        'https://www.bundeskanzleramt.gv.at/bundeskanzleramt/nachrichten-der-bundesregierung/2026.html'}
    start=dt.datetime.fromisoformat('2026-09-30T22:00:00+00:00')
    end=dt.datetime.fromisoformat('2026-11-26T18:00:00+00:00')

    def card(self, month, day, slug):
        return f'<a href="/bundeskanzleramt/nachrichten-der-bundesregierung/2026/{month:02}/{slug}.html"><small class="card-date">{day}. {collector.AUSTRIA_MONTHS[month-1]} 2026</small><h2>Official {slug}</h2></a>'

    def test_monthly_pagination_includes_october_and_november_without_stale_year_page(self):
        requests=[]
        def fetch(url):
            requests.append(url)
            if url.endswith('/2026/10.html'):
                return url,self.card(10,1,'october').encode()
            if url.endswith('/2026/11.html'):
                return url,(self.card(11,26,'first')+'<a href="?currentPage=1">Next</a>').encode()
            if url.endswith('/2026/11.html?currentPage=1'):
                return url,self.card(11,2,'second').encode()
            return url,b'<main>Full original source</main>'
        with patch.object(collector,'fetch',side_effect=fetch), patch.object(collector,'publication_date',return_value=self.end):
            rows,_=collector.discover_austria(self.country,self.start,self.end)
        self.assertEqual(len(rows),3)
        self.assertEqual({r['published_date'] for r in rows},{'2026-10-01','2026-11-26','2026-11-02'})
        self.assertNotIn(self.country['url'],requests)

    def test_stale_month_or_unparseable_page_cannot_pass_as_empty_archive(self):
        for body in (self.card(6,29,'stale'),'<html>Temporary error</html>'):
            with self.subTest(body=body),patch.object(collector,'fetch',return_value=(self.country['url'],body.encode())):
                with self.assertRaises(RuntimeError):
                    collector.discover_austria(self.country,self.start,self.end)

    def fallback_fetch(self, url, *, stale=False, december=False):
        if url.endswith('/2026/12.html'):
            raise urllib.error.HTTPError(url,404,'Not Found',{},None)
        if url.endswith('/2026/10.html'):
            return url,self.card(10,1,'october').encode()
        if url.endswith('/2026/11.html'):
            return url,self.card(11,30,'november').encode()
        if url.endswith('/2026.html'):
            body=self.card(11,29 if stale else 30,'stale' if stale else 'november')
            if december: body+=self.card(12,1,'december')
            return url,(body+'<a href="?currentPage=1">Next</a>').encode()
        if url.endswith('/2026.html?currentPage=1'):
            return url,self.card(10,1,'october').encode()
        return url,b'<main>Full original source</main>'

    def test_missing_live_month_uses_complete_nonstale_year_index(self):
        end=dt.datetime.fromisoformat('2026-12-01T08:00:00+00:00')
        for december in (False,True):
            with self.subTest(december=december),patch.object(collector,'fetch',side_effect=lambda url:self.fallback_fetch(url,december=december)),patch.object(collector,'publication_date',return_value=end):
                rows,_=collector.discover_austria(self.country,self.start,end,now=end)
            self.assertEqual(len(rows),3 if december else 2)
            self.assertEqual(len(rows),len({r['url'] for r in rows}))
            self.assertIn('2026-11-30',{r['published_date'] for r in rows})

    def test_stale_or_truncated_year_index_cannot_hide_missing_current_posts(self):
        end=dt.datetime.fromisoformat('2026-12-01T08:00:00+00:00')
        with patch.object(collector,'fetch',side_effect=lambda url:self.fallback_fetch(url,stale=True)):
            with self.assertRaisesRegex(RuntimeError,'stale or incomplete'):
                collector.discover_austria(self.country,self.start,end,now=end)

    def test_historical_404_and_other_http_errors_are_not_ignored(self):
        now=dt.datetime.fromisoformat('2026-12-01T08:00:00+00:00')
        for code in (404,403,503):
            def unavailable(url):raise urllib.error.HTTPError(url,code,'Unavailable',{},None)
            with self.subTest(code=code),patch.object(collector,'fetch',side_effect=unavailable) as call:
                with self.assertRaises(urllib.error.HTTPError):
                    collector.discover_austria(self.country,self.start,self.end,now=now)
                self.assertEqual(call.call_count,1)

    def test_missing_pagination_page_is_not_an_unpublished_month(self):
        end=dt.datetime.fromisoformat('2026-12-01T08:00:00+00:00')
        def fetched(url):
            if 'currentPage=1' in url:raise urllib.error.HTTPError(url,404,'Not Found',{},None)
            return url,(self.card(12,1,'first')+'<a href="?currentPage=1">Next</a>').encode()
        with patch.object(collector,'fetch',side_effect=fetched):
            with self.assertRaises(urllib.error.HTTPError):
                collector.discover_austria(self.country,end,end,now=end)
