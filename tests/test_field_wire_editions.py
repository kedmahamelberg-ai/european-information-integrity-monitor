from datetime import date
from pathlib import Path
import json
import struct
import sys
import tempfile
import unittest
from importlib.util import find_spec

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from field_wire import archived_video_links, render, search_metadata


class FieldWireEditions(unittest.TestCase):
    def test_expired_video_links_use_original_source_only_for_missing_week(self):
        active = '<a href="/?record=PWY1W7uT6nY&amp;week=2026-W48#evidence">Source</a>'
        expired = active.replace("W48", "W47")
        gov = '<a href="/?record=abc#government">Source</a>'
        available = {("2026-W48", "PWY1W7uT6nY")}
        expected = '<a href="https://www.youtube.com/watch?v=PWY1W7uT6nY">Source</a>'
        for link in (expired, expired.replace("&amp;", "&")):
            result = archived_video_links(active + link + gov, available)
            self.assertEqual(result, active + expected + gov)
            self.assertEqual(archived_video_links(result, available), result)

    @unittest.skipUnless(find_spec("PIL"), "edition image tests require the publish extra")
    def test_rotation_and_intraday_revision(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            archive = root / "archive"

            def build(index, day, key, finding):
                dest = root / str(index)
                dest.mkdir()
                row = dict(id=key, related=True, classification_status="human_reviewed", country_code="NL",
                           country="Netherlands", published_date=f"2026-11-{day}", ticker_message=finding)
                render(dest, {}, {"items": [row]}, archive, date(2026, 11, day))
                return dest / "field-wire"

            first = build(1, 21, "abc", "Original finding.")
            second = build(2, 21, "abc", "Corrected finding.")
            old = second / "2026-11-21"
            html = (old / "index.html").read_text()
            self.assertIn('id="gov-abc"', html)
            self.assertIn("Original finding.", html)
            self.assertIn("Corrected finding.", html)
            self.assertIn("<title>Corrected finding | Field Wire · 2026-11-21</title>", html)
            self.assertIn('href="/?record=abc#government"', html)
            self.assertRegex((second / "index.html").read_text(), r'id="gov-abc-[a-f0-9]{12}"')
            third = build(3, 22, "def", "Next edition.")
            for asset in ("index.html", "preview.png"):
                self.assertEqual((third / old.name / asset).read_bytes(), (old / asset).read_bytes())
            self.assertEqual(struct.unpack(">II", (first / old.name / "preview.png").read_bytes()[16:24]), (1280, 720))
            self.assertEqual(set(json.loads((third / "items.json").read_text())), {"gov-abc", "gov-def"})
            live = (third / "index.html").read_text()
            self.assertIn('href="/field-wire/2026-11-21/"', live)
            self.assertNotIn("Original finding.", live)
            self.assertIn('data-edition="/field-wire/2026-11-22/"', live)
            self.assertNotIn("adsbygoogle", html)

    def test_empty_export_creates_no_edition(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(render(root, {}, {}, root / "archive"), [])
            self.assertNotIn("preview.png", (root / "field-wire/index.html").read_text())

    def test_collection_metadata_and_icon_are_added_to_saved_editions(self):
        old = ('<!doctype html><html><head><title>Field Wire · 2026-11-21 | European Security Monitor</title>'
               '<meta name="description" content="Government &amp; video dispatches.">'
               '<link rel="canonical" href="https://monitor.hamelberg-ai.com/field-wire/2026-11-21/">'
               '</head><body><h1>Field Wire</h1><p>Unchanged source-bound body.</p></body></html>')
        updated = search_metadata(old, "2026-11-21")
        self.assertIn('href="/assets/favicon.png"', updated)
        self.assertEqual(updated.split("<body>")[1], old.split("<body>")[1])
        import re
        encoded = re.search(r'id="field-wire-schema">(.*?)</script>', updated).group(1)
        schema = json.loads(encoded)
        self.assertEqual(schema["@type"], "CollectionPage")
        self.assertEqual(schema["datePublished"], "2026-11-21")
        self.assertEqual(schema["description"], "Government & video dispatches.")
        self.assertEqual(schema["author"]["name"], "Kedma Hamelberg")
        self.assertEqual(search_metadata(updated, "2026-11-21"), updated)

    def test_current_collection_has_descriptive_title_without_an_invented_publication_date(self):
        old = ('<html><head><title>Field Wire | European Security Monitor</title>'
               '<meta property="og:title" content="Field Wire | European Security Monitor">'
               '<link rel="canonical" href="https://monitor.hamelberg-ai.com/field-wire/">'
               '<meta name="description" content="European security dispatches."></head><body></body></html>')
        updated = search_metadata(old)
        self.assertIn("<title>Field Wire: European security dispatches | European AI Security Monitor</title>", updated)
        self.assertNotIn('"datePublished"', updated)
        self.assertEqual(updated.count('id="field-wire-schema"'), 1)

    def test_saved_edition_receives_the_same_masthead_as_current_field_wire(self):
        old = ('<html><head><title>Field Wire · 2026-11-21 | European Security Monitor</title>'
               '<meta name="description" content="Dispatches.">'
               '<link rel="canonical" href="https://monitor.hamelberg-ai.com/field-wire/2026-11-21/">'
               '</head><body><header><a class="brand" href="/">⌖ ESM</a>'
               '<nav><a href="/#monitor">Situation room</a></nav></header></body></html>')
        updated = search_metadata(old, "2026-11-21")
        self.assertIn('<span class="brand-mark">⌖</span><b>EAISM</b>', updated)
        self.assertNotIn('>⌖ ESM</a>', updated)
        self.assertNotIn('European Security Monitor', updated)
        previous = old.replace('⌖ ESM', '<span class="brand-mark">⌖</span><b>ESM</b>'
                               '<span>EUROPEAN SECURITY<br>MONITOR</span>')
        self.assertEqual(search_metadata(previous, "2026-11-21"), updated)
        self.assertEqual(search_metadata(updated, "2026-11-21"), updated)
