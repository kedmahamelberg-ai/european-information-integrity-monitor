import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as collector


class CanadaInlineFormatting(unittest.TestCase):
    def test_mid_word_and_number_splits_preserve_publisher_spacing(self):
        page = """<meta name="dcterms.issued" content="2026-11-20">
        <div class="news-release-container"><h1>Trade mission</h1>
        <p>Visit from No<span class="nowrap">vember 21 to 26</span>.</p>
        <p>More than 1<span class="nowrap">50 Can</span>adian companies
        and 60<span class="nowrap">,000 Cana</span>dians.</p>
        <p>With 2<span class="nowrap">0 fr</span>ee trade agreements
        across <span class="nowrap">60 countries</span>.</p>
        <p>Contacts Staff directory</p></div>"""
        with patch.object(collector, 'fetch', return_value=(None, page.encode())):
            result = collector.canada_news_metadata('https://www.canada.ca/en/news.html')
        self.assertEqual(str(result['day']), '2026-11-20')
        self.assertEqual(result['text'], 'Trade mission Visit from November 21 to 26. '
                         'More than 150 Canadian companies and 60,000 Canadians. '
                         'With 20 free trade agreements across 60 countries.')
