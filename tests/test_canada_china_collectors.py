"""The two additional benchmarks must traverse dated official sources without duplicates."""
import datetime as dt
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import collect_government_news as collector


def atom(entries):
    rows = "".join(f'''<entry><title>{title}</title><updated>{date}</updated>
        <link href="{url}"/></entry>''' for title, date, url in entries)
    return f'<feed xmlns="http://www.w3.org/2005/Atom">{rows}</feed>'.encode()


class BenchmarkCollectorTest(unittest.TestCase):
    def test_agreeing_publication_metadata_takes_precedence_over_speech_date(self):
        markup = (b'<meta name="dcterms.issued" content="2026-11-13">'
                  b'<script type="application/ld+json">{"@type":"NewsArticle",'
                  b'"datePublished":"2026-11-13T09:00:20"}</script>'
                  b'<div class="news-release-container"><p>November 12, 2026</p>'
                  b'<p>' + b'x' * 90 + b'</p></div>')
        with patch.object(collector, 'fetch', return_value=(None, markup)):
            info = collector.canada_news_metadata('source')
        self.assertEqual(info["day"], dt.date(2026, 11, 13))

    def test_explicit_release_dateline_overrides_later_agreeing_cms_dates(self):
        markup = (b'<meta name="dcterms.issued" content="2026-12-09">'
                  b'<script type="application/ld+json">{"@type":"NewsArticle",'
                  b'"datePublished":"2026-12-09"}</script>'
                  b'<div class="news-release-container"><p>From: National Film Board</p>'
                  b'<p>A film will premiere on November 15 at IDFA.</p>'
                  b'<p>October 13, 2026 \xe2\x80\x93 Montreal \xe2\x80\x93 National Film Board of Canada</p>'
                  b'<p>' + b'x' * 90 + b'</p></div>')
        with patch.object(collector, 'fetch', return_value=(None, markup)):
            self.assertEqual(collector.canada_news_metadata('source')['day'], dt.date(2026, 10, 13))

    def test_full_text_attachment_notice_with_other_wording_is_never_article_copy(self):
        record = {"country_code": "CN", "title": "Full text: Keynote address",
                  "url": "https://english.www.gov.cn/news/202610/15/content_WSabc.html"}
        page = (b'<div class="Artical_Content">The following download contains the entire keynote address. '
                b'<a href="//english.www.gov.cn/atts/stream/files/abc">Download the full text of the address.</a></div>')
        with patch.object(collector, "fetch", side_effect=[(None, page), (None, b"invalid Word document")]):
            with self.assertRaisesRegex(RuntimeError, "unsupported Word format"):
                collector.article_text(record)

    def test_legacy_canadian_records_use_the_original_language_from_the_url(self):
        self.assertTrue(collector.is_english_government_source({"country_code": "CA", "url": "https://www.canada.ca/en/news.html"}))
        self.assertFalse(collector.is_english_government_source({"country_code": "CA", "url": "https://www.canada.ca/fr/nouvelles.html"}))

    def test_canadian_page_heading_survives_cache_hits(self):
        markup = (b'<meta name="dcterms.issued" content="2026-10-29">'
                  b'<h1>Infrastructure <em>Announcement</em> in Winnipeg</h1>'
                  b'<div class="news-release-container"><p>' + b'x' * 90 + b'</p></div>')
        cache = {}
        item = {"url": "source", "published_at": "2026-10-29"}
        with patch.object(collector, "fetch", return_value=(None, markup)) as read:
            for _ in range(2):
                self.assertEqual(collector.canada_cached_metadata(item, cache)["title"],
                                 "Infrastructure Announcement in Winnipeg")
            read.assert_called_once()

    def test_advisory_separate_event_date_cannot_override_the_opening_dateline(self):
        page=('<meta name="dcterms.issued" content="2026-10-14">'
              '<div class="news-release-container"><p>From: Agriculture and Agri-Food Canada</p>'
              '<p>October 14, 2026 – Saint-Hugues, Québec - Agriculture and Agri-Food Canada</p>'
              '<p>The ministers will announce investments in AI crop research.</p>'
              '<p>October 15, 2026</p><p>1:55 pm (ET)</p></div>')
        with patch.object(collector,'fetch',return_value=('source',page.encode())):
            self.assertEqual(collector.canada_news_metadata('source')['day'],dt.date(2026,10,14))

    def test_advisory_publication_date_is_distinct_from_its_event_date(self):
        page=('<meta name="dcterms.issued" content="2026-11-26">'
              '<div class="news-release-container"><p>From: National Defence</p>'
              '<p>November 26, 2026 – St. Thomas, Ontario – National Defence</p>'
              '<p>The minister will attend a groundbreaking ceremony.</p>'
              '<p>When: Friday, November 27, 2026</p><p>Time: 1:30 PM EST</p></div>')
        with patch.object(collector,'fetch',return_value=('source',page.encode())):
            self.assertEqual(collector.canada_news_metadata('source')['day'],dt.date(2026,11,26))

    def test_canada_accepts_publishers_html_nbsp_inside_atom_summary(self):
        source=next(x for x in collector.SOURCES if x['iso2']=='CA')
        url='https://www.canada.ca/en/agency/news/2026/10/investment.html'
        feed=atom([('Investment','2026-10-03T12:00:00-04:00',url)]).replace(b'</entry>',b'<summary type="html">Investment of $8.7&nbsp;billion.</summary></entry>')
        with patch.object(collector,'fetch',return_value=(url,feed)),patch.object(collector,'canada_news_metadata',return_value={'day':dt.date(2026,10,3),'alternates':{},'text':'Complete original government announcement.'}):
            items,_=collector.discover_canada(source,dt.datetime(2026,10,1,tzinfo=dt.timezone.utc),dt.datetime(2026,10,5,tzinfo=dt.timezone.utc))
        self.assertEqual([x['url'] for x in items],[url])

    def test_all_news_types_and_distinct_simultaneous_french_items_are_retained(self):
        source=next(x for x in collector.SOURCES if x['iso2']=='CA')
        types=('newsreleases','statements','speeches','readouts','backgrounders','mediaadvisories')
        urls=[f'https://www.canada.ca/en/agency/news/2026/10/{kind}.html' for kind in types]
        french='https://www.canada.ca/fr/agence/nouvelles/2026/10/autre.html'
        stamp='2026-10-03T12:00:00-04:00';seen=[]
        def fetched(url,**_):
            seen.append(url)
            rows=[(kind,stamp,link) for kind,link in zip(types,urls)] if '/en/' in url else [('Distinct French item',stamp,french)]
            return url,atom(rows)
        metadata={'day':dt.date(2026,10,3),'alternates':{},'text':'A complete and distinct original government announcement.'}
        cache={}
        with patch.object(collector,'fetch',side_effect=fetched),patch.object(collector,'canada_news_metadata',return_value=metadata) as read:
            args=(source,dt.datetime(2026,10,1,tzinfo=dt.timezone.utc),dt.datetime(2026,10,5,tzinfo=dt.timezone.utc),cache)
            items,_=collector.discover_canada(*args)
            collector.discover_canada(*args)
        self.assertEqual({x['url'] for x in items},set(urls+[french]))
        self.assertTrue(all('type=' not in url for url in seen))
        self.assertEqual(read.call_count,7)  # unchanged metadata is reused on the second archive check

    def test_publisher_language_pair_is_one_record_despite_different_timestamps(self):
        source=next(x for x in collector.SOURCES if x['iso2']=='CA')
        en='https://www.canada.ca/en/agency/news/2026/10/one.html'
        fr='https://www.canada.ca/fr/agence/nouvelles/2026/10/un.html'
        def fetched(url,**_):
            row=('Original','2026-10-03T12:00:00-04:00',en) if '/en/' in url else ('Traduction','2026-10-04T13:00:00-04:00',fr)
            return url,atom([row])
        metadata={'day':dt.date(2026,10,3),'alternates':{'en':en,'fr':fr},'text':'A complete original government announcement.'}
        with patch.object(collector,'fetch',side_effect=fetched),patch.object(collector,'canada_news_metadata',return_value=metadata) as read:
            items,_=collector.discover_canada(source,dt.datetime(2026,10,1,tzinfo=dt.timezone.utc),dt.datetime(2026,10,5,tzinfo=dt.timezone.utc))
        self.assertEqual([x['url'] for x in items],[en])
        self.assertEqual(items[0]['source_aliases'],[fr]);self.assertEqual(read.call_count,1)

    def test_uk_uses_the_live_prime_minister_office_organisation_filter(self):
        seen = []
        def fetched(url, **_):
            seen.append(url)
            return url, atom([('Old release','2026-10-01T12:00:00Z',
                             'https://www.gov.uk/government/news/old-release')])
        source = next(x for x in collector.SOURCES if x['iso2']=='GB')
        with patch.object(collector,'fetch',side_effect=fetched):
            items,_ = collector.discover_united_kingdom(source,
                dt.datetime(2026,11,25,tzinfo=dt.timezone.utc),
                dt.datetime(2026,11,26,tzinfo=dt.timezone.utc))
        self.assertEqual(items,[])
        self.assertIn('organisations%5B%5D=prime-ministers-office-no-10',seen[0])

    def test_explicit_ai_titles_are_reviewed_first_without_assigning_labels(self):
        neutral={"id":"neutral", "title":"Les ministres ont parlé; j'ai répondu"}
        french={"id":"french", "title":"L'intelligence artificielle et la sécurité"}
        english={"id":"english", "title":"Canada invests in AI safety research"}
        general={"id":"general", "title":"Superintelligence governance proposal"}
        screened={"id":"f674ed27a764f88771ee", "title":"Security training technology"}
        self.assertEqual(collector.classification_order(neutral)[0],2)
        self.assertEqual([collector.classification_order(x)[0] for x in (french,english,general)],[0,0,0])
        self.assertEqual(collector.classification_order(screened)[0],1)
        self.assertTrue(all("topics" not in x for x in (neutral,french,english,general,screened)))

    def test_canada_keeps_french_only_release_but_deduplicates_translation(self):
        source=next(x for x in collector.SOURCES if x["iso2"]=="CA")
        en='https://www.canada.ca/en/agency/news/2026/10/one.html'
        fr='https://www.canada.ca/fr/agence/nouvelles/2026/10/un.html'
        fr_only='https://www.canada.ca/fr/agence/nouvelles/2026/10/deux.html'
        older='2026-09-30T12:00:00-04:00'
        shared='2026-10-03T12:00:00-04:00'
        unique='2026-10-02T12:00:00-04:00'
        def fetched(url,**_):
            # The live API returns an empty feed for its date-filter query.
            if 'publishedDate%3E=' in url or 'publishedDate=' in url:
                return url,b'<feed xmlns="http://www.w3.org/2005/Atom"><updated>Invalid date</updated></feed>'
            if '/en/' in url:
                return url,atom([('English release',shared,en),('Older release',older,en)])
            return url,atom([('Communiqué traduit',shared,fr),('Communiqué français',unique,fr_only),('Ancien',older,fr)])
        def issued(url): return {'day': dt.date(2026,10,2) if url==fr_only else dt.date(2026,10,3), 'alternates': {'en':en, 'fr':fr} if url in (en,fr) else {}, 'text':'Complete original federal announcement.'}
        with patch.object(collector,'fetch',side_effect=fetched),patch.object(collector,'canada_news_metadata',side_effect=issued):
            items,_=collector.discover_canada(source,dt.datetime(2026,10,1,tzinfo=dt.timezone.utc),dt.datetime(2026,10,5,tzinfo=dt.timezone.utc))
        self.assertEqual({x['url'] for x in items},{en,fr_only})
        self.assertTrue(all(x['publication_precision']=='day' for x in items))
        self.assertEqual(collector.COUNTRY_ISO3['CA'],'CAN')

    def test_canada_excludes_a_feed_update_for_a_prelaunch_release(self):
        source=next(x for x in collector.SOURCES if x['iso2']=='CA')
        old='https://www.canada.ca/fr/agence/nouvelles/2026/09/ancien.html'
        # The English feed must still contain a valid entry; only the French
        # item has an original date before the requested collection window.
        en='https://www.canada.ca/en/agency/news/2026/10/new.html'
        def feed(url,**_):
            return url,atom([('New release','2026-10-30T12:00:00-04:00',en)] if '/en/' in url else [('Ancien communiqué','2026-10-30T09:48:12-04:00',old)])
        with patch.object(collector,'fetch',side_effect=feed),patch.object(collector,'canada_news_metadata',side_effect=lambda u:{'day':dt.date(2026,9,4) if u==old else dt.date(2026,10,30),'alternates':{},'text':'Complete original federal announcement.'}):
            items,_=collector.discover_canada(source,dt.datetime(2026,10,1,tzinfo=dt.timezone.utc),dt.datetime(2026,10,31,tzinfo=dt.timezone.utc))
        self.assertEqual([x['url'] for x in items],[en])

    def test_china_accepts_official_policy_link_in_news_archive_and_stops_at_start(self):
        source=next(x for x in collector.SOURCES if x['iso2']=='CN')
        policy='https://english.www.gov.cn/policies/latestreleases/202610/05/content_WS6abc1234.html'
        older='https://english.www.gov.cn/news/202609/30/content_WS6abc5678.html'
        page=f'''<div class="TopNews_List_Div"><ul>
          <li><h3><a href="{policy}">State Council policy</a></h3><h4>2026/10/05</h4></li>
          <li><h3><a href="{older}">Older story</a></h3><h4>2026/09/30</h4></li>
          </ul></div>'''.encode()
        with patch.object(collector,'fetch',return_value=(source['url'],page)) as fetched,patch.object(collector,'article_text',return_value='Full official article'):
            items,_=collector.discover_china(source,dt.datetime(2026,10,1,tzinfo=dt.timezone.utc),dt.datetime(2026,10,6,tzinfo=dt.timezone.utc))
        self.assertEqual([x['url'] for x in items],[policy])
        self.assertEqual(fetched.call_count,1)
        self.assertEqual(collector.COUNTRY_ISO3['CN'],'CHN')


if __name__=='__main__': unittest.main()
