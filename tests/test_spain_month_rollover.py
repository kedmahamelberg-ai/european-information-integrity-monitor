import datetime as dt
import sys
import unittest
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as gov

SOURCE = {'iso2': 'ES', 'name': 'Spain', 'url': 'https://www.lamoncloa.gob.es/archive'}
START = dt.datetime.fromisoformat('2026-12-01T10:00:00+00:00')
END = dt.datetime.fromisoformat('2027-01-01T08:00:00+00:00')


def listing(month, count, contents):
    return (f'<input id="hdnFilterDate" value="{month}"><input id="hdnResultsCount" value="{count}">'
            '<input type="hidden" name="__VIEWSTATE" value="state">'
            '<input type="hidden" name="__EVENTVALIDATION" value="validation">' + contents)


DECEMBER_CARD = ('<li class="advanced-new"><p class="title-advanced-news">'
                 '<a href="/press/transport">Transport grants</a></p><span class="date">30.12.2026</span></li>')


class SpainRolloverTests(unittest.TestCase):
    def discover(self, january):
        requests = []

        def post(url, fields):
            month = next(v for k, v in fields.items() if k.endswith('$ddlMonth'))
            requests.append(month)
            return listing('202612', 1, DECEMBER_CARD) if month == '12' else january

        landing = listing('202701', 5, DECEMBER_CARD)
        with patch.object(gov, 'fetch', return_value=(SOURCE['url'], landing.encode())), patch.object(gov, 'spain_post', side_effect=post):
            rows, _ = gov.discover_spain(SOURCE, START, END)
        self.assertEqual(requests, ['12', '1'])
        return rows

    def test_explicit_empty_january_keeps_december_once(self):
        rows = self.discover(listing('202701', 0, 'No se han encontrado resultados'))
        self.assertEqual([r['published_date'] for r in rows], ['2026-12-30'])

    def test_unverified_month_preserves_only_completed_months_and_leaves_coverage_open(self):
        for count, contents in [(1, DECEMBER_CARD), (0, DECEMBER_CARD), (0, '')]:
            with self.subTest(count=count, contents=contents):
                with self.assertRaises(gov.SpainMonthGap) as caught:
                    self.discover(listing('202701', count, contents))
                future = Future()
                future.set_exception(caught.exception)
                records, _, gap = gov.discovery_result(future, SOURCE, False)
                self.assertIs(gap, caught.exception)
                self.assertEqual([r['published_date'] for r in records], ['2026-12-30'])
                with self.assertRaises(gov.SpainMonthGap):
                    gov.discovery_result(future, SOURCE, True)
