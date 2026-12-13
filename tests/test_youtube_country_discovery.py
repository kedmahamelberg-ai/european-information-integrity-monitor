import unittest

from eiim.services import country_search_queries
from scripts.check_youtube_country_discovery import missing_queries


class YouTubeCountryDiscoveryTest(unittest.TestCase):
    def test_complete_frame_includes_france_and_all_configured_countries(self):
        expected = country_search_queries()
        self.assertIn("FR", expected)
        self.assertIn('"France"', expected["FR"])
        self.assertEqual(len(expected), 52)
        queries = list(expected.values())
        self.assertEqual(missing_queries(queries), [])
        queries.remove(expected["FR"])
        self.assertEqual(missing_queries(queries), ["FR"])


if __name__ == "__main__":
    unittest.main()
