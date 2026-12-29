import datetime as dt
from concurrent.futures import Future
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as gov


class EstonianWindow(unittest.TestCase):
    source = dict(iso2='EE', name='Estonia', url='https://www.valitsus.ee/')
    end = dt.datetime(2026, 12, 29, 14, tzinfo=dt.timezone.utc)
    body = b'<rss><channel><item><title>News</title><link>https://valitsus.ee/uudised/news</link><pubDate>Tue, 29 Dec 2026 12:22:28 +0200</pubDate><guid>45099 at https://www.valitsus.ee/</guid></item></channel></rss>'

    def test_window_gap_stages_only_validated_entries(self):
        future = Future()
        with patch.object(gov, 'fetch', return_value=('', self.body)):
            with self.assertRaises(gov.EstoniaWindowGap) as error:
                gov.discover_estonia(self.source, self.end - dt.timedelta(days=90), self.end)
        future.set_exception(error.exception)
        rows, _, gap = gov.discovery_result(future, self.source, False)
        self.assertIs(gap, error.exception)
        self.assertEqual(rows[0]['estonia_rss_id'], '45099')
        self.assertEqual(rows[0]['text'], '')
        self.assertIsNotNone(gov.match_record(rows[0], gov.index_records(rows)))
        self.assertEqual(gov.source_failure_diagnostic(gap)['error_category'], 'archive_window_incomplete')
        with self.assertRaises(gov.EstoniaWindowGap):
            gov.discovery_result(future, self.source, True)
        with self.assertRaises(gov.EstoniaWindowGap):
            gov.discovery_result(future, dict(iso2='SK'), False)
        future = Future()
        future.set_exception(RuntimeError('Invalid feed'))
        with self.assertRaisesRegex(RuntimeError, 'Invalid feed'):
            gov.discovery_result(future, self.source, False)

    def test_slovak_maintenance_is_not_empty_coverage(self):
        body = '<title>Údržba systému</title>Na webovom sídle práve prebieha údržba.'.encode()
        with patch.object(gov, 'fetch', return_value=('', body)):
            with self.assertRaises(gov.SlovakMaintenance) as error:
                gov.discover_slovakia(dict(url='https://www.vlada.gov.sk/tlacove-spravy/'), self.end, self.end)
        self.assertEqual(gov.source_failure_diagnostic(error.exception)['error_category'], 'possible_service_outage')
