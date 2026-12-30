import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import audit_government_sources as audit
from government_reviews import apply_confirmed_corrections


class NoticeHeading(unittest.TestCase):
    def test_notice_heading_independent_of_body_and_date(self):
        for code in ('EE', 'IT'):
            url = 'https://example.org/notice'
            item = dict(country_code=code, id='example', url=url, title='Official notice',
                        published_date='2026-12-29', topics=['cyber'])
            body = b'<h1>Official notice</h1>'
            issue = dict(field='title', kind='source_extraction', evidence='Body', explanation='Wrong heading')
            with patch.object(audit, 'fetch', return_value=(url, body)), \
                 patch.object(audit, 'article_text', return_value='Full communication. ' * 10), \
                 patch.object(audit, 'retain_source_evidence'), \
                 patch.object(audit, 'audit_model', return_value=[issue]) as model:
                self.assertNotIn(issue, audit.audit_one(item))
                self.assertEqual(model.call_args.kwargs['official_title'], item['title'])
                if code == 'IT':
                    self.assertEqual(model.call_args.kwargs['official_date'], item['published_date'])
            with patch.object(audit, 'fetch', return_value=(url+'/other', body)):
                self.assertEqual(audit.official_page_metadata(item), (None, None))
            self.assertTrue(audit.supported_issue(item, issue, official_title='Another title'))

    def test_gansu(self):
        pin, = json.loads((ROOT / 'data/government_corrections.d/2026-12-30-gansu.json').read_text())
        row = dict(pin['reviewed_identity'], id=pin['id'], classification_status='provisional',
                   **pin['quote_context'])
        for _ in range(2):
            self.assertEqual(apply_confirmed_corrections([row], [pin]), ([pin['id']], []))
            for field in [row, row['viewpoints'][0]]:
                self.assertIn(field['evidence_quote'], pin['reviewed_source_text'])
        self.assertEqual(apply_confirmed_corrections([dict(row, human_reviewed=True)], [pin]), ([], [pin['id']]))
