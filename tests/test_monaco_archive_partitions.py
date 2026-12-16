"""The Monaco archive's date ties must not lose records at offset page boundaries."""
import datetime as dt
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect_government_news as collector

COUNTRY = {"name": "Monaco", "url": "https://www.gouv.mc/actualites"}
START = dt.datetime(2026, 12, 3, tzinfo=collector.MONACO)
END = dt.datetime(2026, 12, 4, 23, 59, tzinfo=collector.MONACO)


def card(slug, day):
    return (f'<a href="/actualites/{slug}"><h3>{slug}</h3>'
            f'<span class="text-sm text-contrast uppercase font-semibold">{day} décembre 2026</span></a>')


class MonacoArchivePartitionTests(unittest.TestCase):
    def test_splits_multi_page_date_ties_before_consuming_offsets(self):
        requests = []
        def read(url, timeout):
            query = parse_qs(urlparse(url).query)
            requests.append(query)
            self.assertEqual(query["limit"], ["60"])
            if query["date_from"] != query["date_end"]:
                return None, (card("unstable", 4) + '<a href="?page=2" rel="next">Next</a>').encode()
            day = 3 if query["date_from"][0].endswith("03") else 4
            return None, card("item-" + str(day), day).encode()
        with patch.object(collector, "fetch", side_effect=read):
            rows, _ = collector.discover_monaco(COUNTRY, START, END)
        self.assertEqual({row["url"].rsplit("/", 1)[-1] for row in rows}, {"item-3", "item-4"})
        self.assertEqual(len(requests), 3)

    def test_more_than_60_in_one_day_remains_unverified(self):
        page = (card("item", 3) + '<a href="?page=2" rel="next">Next</a>').encode()
        with patch.object(collector, "fetch", return_value=(None, page)):
            with self.assertRaisesRegex(RuntimeError, "exceeds 60 results in one day"):
                collector.discover_monaco(COUNTRY, START, START)

    def test_actual_duplicate_in_one_page_remains_an_error(self):
        page = (card("same", 3) * 2).encode()
        with patch.object(collector, "fetch", return_value=(None, page)):
            with self.assertRaisesRegex(RuntimeError, "repeated an article"):
                collector.discover_monaco(COUNTRY, START, START)


if __name__ == "__main__":
    unittest.main()
