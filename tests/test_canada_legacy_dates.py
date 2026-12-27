import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from government_reviews import apply_confirmed_corrections, load_confirmed_corrections
import collect_government_news as collector


class CanadaLegacyDates(unittest.TestCase):
    def test_issue_day_preserves_original_review(self):
        reviews = load_confirmed_corrections(ROOT / 'data/government_corrections.json')
        dates = {'85d3e473d6420fa1a802': ('2026-10-02', '2026-10-01T04:00:00+00:00'),
                 '928a81ddd411553c9ab8': ('2026-11-12', '2026-11-11T05:00:00+00:00')}
        for key, (before, after) in dates.items():
            review = next(r for r in reviews if r['id'] == key)
            pin = review['issue_day_followup']
            row = dict(pin['reviewed_identity'], id=key, classification_status='provisional',
                       country_code='CA', publication_precision='day', published_date=before)
            markup = (f'<meta name="dcterms.issued" content="{after[:10]}">'
                      '<div class="news-release-container"><p>' + pin['reviewed_source_text'] + '</p></div>')
            with patch.object(collector, 'fetch', return_value=(None, markup.encode())):
                self.assertEqual(collector.canada_release_date(row['url']).isoformat(), after[:10])
            for edit in ({'human_reviewed': True}, {'source_revision_pending': True},
                         {'source_text_sha256': '0'*64}, {'published_date':'2026-12-01'},
                         {'title':'changed'}, {'publication_precision':'instant'}):
                test = dict(row, **edit)
                self.assertEqual(apply_confirmed_corrections([test], reviews), ([], [key]))
                self.assertEqual(test, dict(row, **edit))
            original = dict(review)
            original.pop('issue_day_followup')
            expected = row.copy()
            self.assertEqual(apply_confirmed_corrections([expected], [original]), ([key], []))
            expected.update(published_at=after, published_date=after[:10],
                            source_text_sha256=pin['reviewed_source_sha256'])
            for _ in range(2):
                self.assertEqual(apply_confirmed_corrections([row], reviews), ([key], []))
                self.assertEqual(row, expected)
