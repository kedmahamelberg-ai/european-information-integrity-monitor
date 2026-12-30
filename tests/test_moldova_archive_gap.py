import datetime as dt
from concurrent.futures import Future
from unittest import TestCase
from unittest.mock import patch
import collect_government_news as g
from government_coverage import publisher_identity


class CabinetArchive(TestCase):
    def test_incomplete_history(self):
        country = dict(name='Moldova', iso2='MD', url='https://gov.md/ro/categorii-noutati/comunicate-de-presa')
        start = dt.datetime(2026, 10, 1, tzinfo=dt.timezone.utc)
        end = dt.datetime(2026, 12, 30, 14, tzinfo=dt.timezone.utc)
        card = b'<article class="item post"><h2 class="post-title"><a href="/ro/comunicate-de-presa/brief">Title</a></h2><time datetime="2026-12-30T12:42:00+02:00"></time></article>'
        with patch.object(g, 'fetch', side_effect=[('',card),('',b'')]):
            with self.assertRaises(g.MoldovaWindowGap) as exc:
                g.discover_moldova(country, start, end)
        job = Future()
        job.set_exception(exc.exception)
        entries, _, gap = g.discovery_result(job, country, False)
        self.assertIs(gap, exc.exception)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]['published_at'],'2026-12-30T10:42:00+00:00')
        with self.assertRaises(g.MoldovaWindowGap):
            g.discovery_result(job, country, True)
        with patch.object(g, 'fetch', return_value=('',b'')):
            with self.assertRaisesRegex(RuntimeError,'no dated cards'):
                g.discover_moldova(country, start, end)

    def test_alias_preserves_existing_id(self):
        path = '/ro/comunicate-de-presa/brief'
        old = 'https://gov.md'+path
        alias = 'https://gov.md/index.php'+path
        row = dict(id='saved', url=old, country_code='MD')
        self.assertIs(g.match_record(dict(row,url=alias),g.index_records([row])),row)
        self.assertNotEqual(publisher_identity('MD',old),publisher_identity('MD',alias+'-2'))
        self.assertNotEqual(publisher_identity('MD',old),publisher_identity('MD',alias.replace('gov.md','other.md')))
