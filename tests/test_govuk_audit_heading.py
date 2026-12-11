"""A GOV.UK image caption is not the official article heading."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import audit_government_sources as audit


class GovUKAuditHeading(unittest.TestCase):
    def test_exact_official_h1_defeats_caption_based_title_allegation(self):
        title = ('Prime Minister Andy Burnham thanks Armed Forces personnel and '
                 'families for their sacrifices to protect the nation ahead of Christmas')
        caption = ('Prime Minister Andy Burnham meets military families and children '
                   'at RAF Brize Norton to thank them for their sacrifices')
        markup = f'<html><h1>{title}</h1><figcaption>{caption}</figcaption></html>'
        item = {'country_code': 'GB', 'url': 'https://www.gov.uk/government/news/example',
                'title': title}
        allegation = {'field': 'title', 'kind': 'source_extraction',
                      'evidence': caption, 'explanation': 'The caption differs from the saved title.'}
        with patch.object(audit, 'fetch', return_value=(None, markup.encode())) as fetch:
            official_title, official_date = audit.official_page_metadata(item)
        fetch.assert_called_once_with(item['url'], timeout=20)
        self.assertEqual(official_title, title)
        self.assertIsNone(official_date)
        self.assertFalse(audit.supported_issue(item, allegation, official_title=official_title))


if __name__ == '__main__':
    unittest.main()
