import datetime as dt
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import collect_government_news as collector


class AndorraEncodedNewsUrlTests(unittest.TestCase):
    country={"name":"Andorra","iso2":"AD","url":"https://www.govern.ad/ca/actualitat"}
    start=dt.datetime.fromisoformat("2026-12-10T23:00:00+00:00")
    end=dt.datetime.fromisoformat("2026-12-11T22:59:59+00:00")
    official="https://www.govern.ad/ca/w/el-servei-de-pol%C3%ADtica-ling%C3%BC%C3%ADstica-distribueix-un-vocabulari-d-especialitats-m%C3%A8diques-entre-el-personal-del-saas"

    @staticmethod
    def card(url,date):
        return (f'<li class="card_gac"><p class="card-title"><a href="{url}">Official news</a></p>'
                f'<span class="icon-calendar"></span>{date}</li>')

    def test_encoded_catalan_slug_from_official_archive_is_discovered_unchanged(self):
        page=(self.card(self.official,"11 de desembre 2026")+
              self.card("https://www.govern.ad/ca/w/older-news","10 de desembre 2026"))
        with patch.object(collector,"fetch",return_value=(self.country["url"],page.encode())):
            rows,_=collector.discover_andorra(self.country,self.start,self.end)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["url"],self.official)
        self.assertEqual(rows[0]["published_date"],"2026-12-11")

    def test_encoded_path_separator_and_external_host_remain_rejected(self):
        for url in ("https://www.govern.ad/ca/w/unsafe%2Fchild",
                    "https://www.govern.ad/ca/w/unsafe%2ehtml",
                    "https://other.example/ca/w/official-news"):
            with self.subTest(url=url):
                page=self.card(url,"11 de desembre 2026")
                with patch.object(collector,"fetch",return_value=(self.country["url"],page.encode())):
                    with self.assertRaises(RuntimeError):
                        collector.discover_andorra(self.country,self.start,self.end)


if __name__=="__main__":
    unittest.main()
