"""Keep Iceland's complete article readable when its HTML embeds large photos."""

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import collect_government_news as collector


class IcelandEmbeddedImageTests(unittest.TestCase):
    URL = ("https://www.stjornarradid.is/efst-a-baugi/frettir/stok-frett/"
           "2026-12-09-baett-samkeppnisskilyrdi-islenskra-gluggaframleidenda-"
           "faggiltar-gluggaprofanir-loksins-mogulegar-her-a-landi")

    def test_large_embedded_photograph_does_not_replace_article_text(self):
        markup = ("<main><p>Accredited window testing is now available in Iceland.</p>"
                  "<p>The minister also changed the building regulations.</p>"
                  "<img src=\"data:image/jpeg;base64," + "A" * 2_100_000 + "\">"
                  "</main>").encode()
        self.assertGreater(len(markup), 2_000_000)
        with mock.patch.object(collector, "fetch", return_value=(self.URL, markup)) as fetch:
            article = collector.article_text({"country_code": "IS", "url": self.URL})
        fetch.assert_called_once_with(self.URL, limit=24_000_000, timeout=25)
        self.assertIn("Accredited window testing", article)
        self.assertIn("changed the building regulations", article)
        self.assertNotIn("data:image", article)

    def test_larger_read_is_restricted_to_official_icelandic_article(self):
        with mock.patch.object(collector, "fetch") as fetch:
            with self.assertRaisesRegex(RuntimeError, "outside the verified official"):
                collector.article_text({"country_code": "IS", "url": "https://example.com/news"})
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
