import copy
import datetime as dt
import hashlib
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as collector
import government_reviews as reviews


class SourceReviewTests(unittest.TestCase):
    def test_exact_seed_and_hold(self):
        for included in (True, False):
            source = ('The regulator fined a company for deploying an AI chatbot.' if included
                      else 'Cooperation priorities include mining, artificial intelligence, transport and trade.')
            error = ('ai_announcement_headline_lacks_ai' if included
                     else 'ai_announcement_evidence_only_broad_list')
            sha = hashlib.sha256(source.encode()).hexdigest()
            attempt = dict(status='failed', source=source, source_sha256=sha, error=error,
                           validation_note=error, error_type='ModelOutputError', request_number=2)
            item = dict(id='test', url='https://example.org/release', classification_status='provisional',
                        ai_announcement_attempt=attempt, topics=['cyber'],
                        ai_announcement=dict(status='unverified', reason='ModelOutputError:'+error))
            ai = dict(substantive=included, evidence_quote=source if included else '',
                      headline='Regulator fines company over AI chatbot' if included else '',
                      summary=source if included else '')
            row = dict(id='test', reviewed_ai_rejection=error, reviewed_source_sha256=sha,
                       review_origin='source_reviewed_agent', source_url=item['url'],
                       source_evidence_fingerprint=reviews.source_evidence_fingerprint(item),
                       reviewed_ai_announcement=ai)
            for change in (dict(human_reviewed=True), dict(source_revision_pending=True),
                           dict(ai_announcement_attempt={**attempt, 'source':source+'!'}),
                           dict(ai_announcement_attempt={**attempt, 'request_number':1}),
                           dict(classification_diagnostics={'policy_denial':True})):
                bad = dict(item, **change)
                self.assertEqual(reviews.apply_confirmed_corrections([bad], [row]), ([], ['test']))
            before = copy.deepcopy(item)
            for public in (False, False, True, True):
                self.assertEqual(reviews.apply_confirmed_corrections([item], [row], public=public), (['test'], []))
                self.assertEqual(item['topics'], ['cyber'])
                self.assertEqual(item['ai_announcement']['status'], 'included' if included else 'excluded')
                if not public:
                    self.assertEqual(item['ai_announcement_attempt'], before['ai_announcement_attempt'])
                    self.assertTrue(collector.ai_model_review_held(item))

    def test_austrian_visible_date_needs_matching_card_and_heading(self):
        country = dict(name='Austria', iso2='AT', url='https://www.bundeskanzleramt.gv.at/2026.html')
        url = country['url'].replace('2026.html','2026/12/story.html')
        card = {url: dict(day=dt.date(2026,12,10),title='News')}
        with patch.object(collector, 'austria_archive_rows', return_value=card):
            for heading in ('10. Dezember 2026 News', '11. Dezember 2026 News', '10. Dezember 2026 Other'):
                html = f'<main><h1>{heading}</h1><p>Full official release</p></main>'.encode()
                with patch.object(collector,'fetch',return_value=(url,html)) as get:
                    args = country, collector.date_value('2026-12-01'), collector.date_value('2026-12-19')
                    entries,_ = collector.discover_austria(*args)
                    get.assert_not_called()
                    self.assertNotIn('text', entries[0])
                    self.assertEqual(entries[0]['published_date'], '2026-12-10')
                    if heading == '10. Dezember 2026 News':
                        self.assertIn('Full official release', collector.article_text(entries[0]))
                    else:
                        with self.assertRaises(RuntimeError):
                            collector.article_text(entries[0])

    def test_bad_article_does_not_discard_sibling_and_cannot_supply_copy(self):
        day = dt.date(2026, 12, 10)
        country = dict(name='Austria', iso2='AT', url='https://www.bundeskanzleramt.gv.at/2026.html')
        urls = [country['url'].replace('2026.html', f'2026/12/{i}.html') for i in (1, 2)]
        cards = {url: dict(day=day, title='News') for url in urls}
        when = collector.date_value(day.isoformat())
        with patch.object(collector,'austria_archive_rows',return_value=cards), patch.object(
                collector,'fetch',side_effect=[(urls[0], b'<main>Undated</main>'),
                (urls[1], b'<main><time datetime="2026-12-10">10 December</time>Full release</main>')]):
            rows,_ = collector.discover_austria(country,when,when)
            self.assertEqual(len(rows),2)
            with self.assertRaises(RuntimeError):
                collector.article_text(rows[0])
            self.assertIn('Full release',collector.article_text(rows[1]))
