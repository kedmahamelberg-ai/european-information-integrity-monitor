from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_government_sources as audit


class GovUKAuditDate(unittest.TestCase):
    def day(self, tags):
        item = {"country_code": "GB", "url": "https://www.gov.uk/government/news/example"}
        with patch.object(audit, "fetch", return_value=(None, tags.encode())):
            return audit.official_page_metadata(item)[1]

    def test_publication_not_update(self):
        tags = '<meta name="govuk:public-updated-at" content="2026-12-01T10:00:00Z">'
        self.assertIsNone(self.day(tags))
        tags += '<meta name="govuk:first-published-at" content="2026-11-12T21:22:29+00:00">'
        self.assertEqual(self.day(tags), "2026-11-12")
        issue = dict(field="published_date", kind="date", evidence="date", explanation="wrong day")
        self.assertFalse(audit.supported_issue({"published_date": "2026-11-12"}, issue, official_date=self.day(tags)))
        self.assertTrue(audit.supported_issue({"published_date": "2026-11-11"}, issue, official_date=self.day(tags)))

    def test_summer_and_ambiguous_values(self):
        tag = '<meta content="{}" name="govuk:first-published-at">'
        self.assertEqual(self.day(tag.format("2026-07-14T23:30:00Z")), "2026-07-15")
        self.assertIsNone(self.day(tag.format("2026-07-14")))
        self.assertIsNone(self.day(tag.format("invalid")))
        self.assertIsNone(self.day(tag.format("2026-07-14T23:30:00Z")+tag.format("2026-07-16T00:00:00Z")))
