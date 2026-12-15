import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect_government_news as gov
import audit_government_sources as audit
from government_display import display_snapshot


class EmbassyRelease(unittest.TestCase):
    def test_once_and_preserve_reviews(self):
        rows = {}
        gov.include_china_embassy_release(rows)
        item, = display_snapshot({"items":list(rows.values())})["items"]
        self.assertEqual(item["published_date"], "2026-10-01")
        self.assertIn("artificial_intelligence", item["topics"])
        rows[item["id"]]["human_reviewed"] = True
        gov.include_china_embassy_release(rows)
        self.assertTrue(rows[item["id"]]["human_reviewed"])
        zh = {"existing": {"url":gov.CN_EMBASSY_ZH}}
        gov.include_china_embassy_release(zh)
        self.assertEqual(len(zh), 1)

    def test_date_and_source_change(self):
        row = {"country_code":"CN", "url":gov.CN_EMBASSY_AI}
        data = b'<div id="doctitle">AI dialogue</div><div class="date">2026/10/01 17:15</div>'
        with patch.object(audit, "fetch", return_value=(None, data)):
            self.assertEqual(audit.china_page_metadata(row), ("AI dialogue", "2026-10-01"))
        with patch.object(gov, "fetch", return_value=(None, data)):
            with self.assertRaisesRegex(RuntimeError, "statement changed"):
                gov.article_text(row)
