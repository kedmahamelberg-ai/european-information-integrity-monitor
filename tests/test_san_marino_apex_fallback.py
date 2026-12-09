"""The official apex feed is a bounded transport fallback, not a bypass."""
import datetime as dt
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import collect_government_news as collector


class SanMarinoApexFallbackTests(unittest.TestCase):
    def setUp(self):
        self.country={'name':'San Marino','url':'https://www.gov.sm/pub1/EsteriSM/Ufficio-Stampa/News-e-Comunicati.html'}
        self.start=dt.datetime(2026,10,1,tzinfo=dt.timezone.utc)
        self.end=dt.datetime(2026,12,9,tzinfo=dt.timezone.utc)
        self.empty=json.dumps({'results':[],'total':0,'limit':250,'offset':0}).encode()

    def test_timeout_uses_only_same_official_feed_on_apex_host(self):
        timeout=RuntimeError('IPv4 fetch failed: curl: (28) Connection timed out after 60002 milliseconds')
        with patch.object(collector,'fetch_archive_with_route_fallback',side_effect=[timeout,('https://gov.sm/',self.empty)]) as fetch:
            entries,_=collector.discover_san_marino(self.country,self.start,self.end)
        self.assertEqual(entries,[])
        self.assertEqual(fetch.call_count,2)
        first,second=(call.args[0] for call in fetch.call_args_list)
        self.assertEqual(second,first.replace('https://www.gov.sm/','https://gov.sm/',1))
        self.assertEqual(fetch.call_args_list[0].kwargs,fetch.call_args_list[1].kwargs)

    def test_nontransport_failure_and_malformed_apex_page_fail_closed(self):
        with patch.object(collector,'fetch_archive_with_route_fallback',side_effect=RuntimeError('Official source exceeds the bounded reader limit')) as fetch:
            with self.assertRaisesRegex(RuntimeError,'bounded reader'):
                collector.discover_san_marino(self.country,self.start,self.end)
            self.assertEqual(fetch.call_count,1)
        timeout=RuntimeError('IPv4 fetch failed: curl: (28) Operation timed out')
        bad=json.dumps({'results':[],'total':1,'limit':250,'offset':0}).encode()
        with patch.object(collector,'fetch_archive_with_route_fallback',side_effect=[timeout,('https://gov.sm/',bad)]):
            with self.assertRaisesRegex(RuntimeError,'archive is incomplete'):
                collector.discover_san_marino(self.country,self.start,self.end)


if __name__=='__main__':unittest.main()
