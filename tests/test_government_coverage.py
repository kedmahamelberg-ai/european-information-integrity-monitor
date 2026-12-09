import datetime as dt
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_government_news as collector
import government_coverage as coverage
from verify_government_source_coverage import verify


class GovernmentCoverageTests(unittest.TestCase):
    def setUp(self):
        self.end=dt.datetime.fromisoformat('2026-11-26T14:00:00+00:00')
        self.zones={'US':ZoneInfo('America/New_York'),'CA':ZoneInfo('America/Toronto')}

    def test_missing_daily_proof_reconciles_history_in_source_timezone(self):
        start,full=coverage.discovery_window({'source_cursors':{'CA':self.end.isoformat()}},'CA',self.end,self.zones)
        self.assertEqual(start.isoformat(),'2026-10-01T04:00:00+00:00')
        self.assertTrue(full)
        self.assertEqual(coverage.discovery_window({},'US',self.end,self.zones)[0].isoformat(),
                         '2026-10-04T04:00:00+00:00')

    def test_next_day_rescans_history_and_same_day_revisits_backdated_posts(self):
        state={'source_cursors':{'US':self.end.isoformat()},'source_reconciliations':{
            'US':{'policy':coverage.POLICY,'day':'2026-11-26'}}}
        start,full=coverage.discovery_window(state,'US',self.end,self.zones)
        self.assertEqual(start,self.end-dt.timedelta(days=14));self.assertFalse(full)
        self.assertTrue(coverage.discovery_window(state,'US',self.end+dt.timedelta(days=1),self.zones)[1])

    def test_changed_policy_cannot_reuse_old_complete_proof(self):
        state={'source_reconciliations':{'US':{'policy':'old-narrow-scope','day':'2026-11-26'}}}
        self.assertTrue(coverage.discovery_window(state,'US',self.end,self.zones)[1])

    def test_explicit_calendar_start_uses_each_publishers_local_midnight(self):
        zones={'CN':ZoneInfo('Asia/Shanghai'),'CA':self.zones['CA']}
        for code in zones:
            start,full=coverage.discovery_window({},code,self.end,zones,dt.date(2026,10,1))
            self.assertEqual(start.astimezone(zones[code]).isoformat()[:19],'2026-10-01T00:00:00')
            self.assertTrue(full)

    def test_omitted_active_source_cannot_be_reported_as_complete_coverage(self):
        item,proof=self.proof();proof['active_country_codes'].append('CA')
        with self.assertRaisesRegex(ValueError,'omits'):
            verify(proof,{'as_of':self.end.isoformat(),'items':[item]})

    def test_cms_slug_change_keeps_existing_id_and_human_correction(self):
        old={'id':'preserve-this-id','country_code':'KZ','url':'https://primeminister.kz/kz/news/old-title-32004',
             'human_reviewed':True,'english_summary':'Owner approved copy.'}
        entry={'country_code':'KZ','url':'https://primeminister.kz/kz/news/digital_office/new-title-32004'}
        found=coverage.match_record(entry,coverage.index_records([old]));self.assertIs(found,old)
        coverage.register_aliases(found,entry)
        self.assertEqual(old['id'],'preserve-this-id');self.assertEqual(old['english_summary'],'Owner approved copy.')
        self.assertEqual(old['source_aliases'],[entry['url']])

    def test_tracking_query_order_and_fragment_are_not_new_announcements(self):
        a='https://www.gov.sm/pub1/news?idItem=17128c60-f60c-4702-8bbf-e527ebb0be60&utm_source=x'
        b='https://www.gov.sm/pub1/renamed?idItem=17128c60-f60c-4702-8bbf-e527ebb0be60#detail'
        self.assertEqual(coverage.publisher_identity('SM',a),coverage.publisher_identity('SM',b))
        self.assertEqual(coverage.publisher_identity('AD','https://gov.example/a?b=2&a=1&utm_source=x#part'),
                         coverage.publisher_identity('AD','https://gov.example/a?a=1&b=2'))

    def test_malta_language_pair_preserves_an_existing_reviewed_release(self):
        old={'id':'keep-maltese-id','country_code':'MT','human_reviewed':True,
             'url':'https://departmentofinformation.gov.mt/press-release/2026/pr261927'}
        entry={'country_code':'MT','url':'https://departmentofinformation.gov.mt/press-release/2026/pr261927-0'}
        self.assertIs(coverage.match_record(entry,coverage.index_records([old])),old)

    def test_different_documents_or_countries_cannot_merge_by_title_or_time(self):
        first={'id':'one','country_code':'CA','url':'https://www.canada.ca/en/a/news/2026/11/one.html'}
        other={'country_code':'CA','url':'https://www.canada.ca/en/a/news/2026/11/two.html'}
        self.assertIsNone(coverage.match_record(other,coverage.index_records([first])))

    def swiss_page(self, offset, total=170):
        rows = [dict(publishers=["89"], newsCategory="medienmitteilung",
                     langGroupId=f"release-{i}", publishDate=self.end.isoformat(),
                     title=f"Release {i}", text=[f"Complete source {i}."])
                for i in range(offset, min(offset+50, total))]
        # The paging count includes non-release rows, even though we exclude them.
        if offset == 50:
            rows[0]["newsCategory"] = "rede"
        return dict(offset=offset, limit=50, pageResults=total, items=rows)

    def test_swiss_server_capped_page_size_never_skips_records(self):
        pages = [self.swiss_page(offset) for offset in (0,50,100,150)]
        responses = [("api", json.dumps(page).encode()) for page in pages]
        with patch.object(collector, "fetch", side_effect=responses) as fetch:
            items,_ = collector.discover_switzerland(dict(name="Switzerland",url="archive"),
                                                     self.end-dt.timedelta(days=60),self.end)
        from urllib.parse import urlsplit, parse_qs
        offsets = [int(parse_qs(urlsplit(call.args[0]).query)["offset"][0]) for call in fetch.call_args_list]
        self.assertEqual(offsets, [0,50,100,150])
        self.assertEqual(len(items), 169)
        expected = {f"https://www.admin.ch/de/newnsb/release-{i}" for i in range(170) if i!=50}
        self.assertEqual({i["url"] for i in items}, expected)
        self.assertTrue(all(i["country_code"]=="CH" for i in items))

    def test_croatian_archive_follows_page_twenty_to_terminal_empty_page(self):
        # The official October–December filter had three 1 October cards on
        # page 20 and linked page 21, which was empty on 9 December 2026.
        country={'name':'Croatia','url':'https://vlada.gov.hr/vijesti/8'}
        def page(number):
            if number==21:
                return '<div class="news-list-wrapper"></div>'
            count=3 if number==20 else 12
            cards=''.join(
                f'<div class="news-list-item"><a href="/vijesti/release-{number}-{i}/{number*100+i}">'
                f'<h2>Release {number}-{i}</h2></a><div class="date-list">01.10.2026.</div>'
                for i in range(count))
            return ('<div class="news-list-wrapper">'+cards+
                    f'<div class="pagination-wrapper"><a href="?page={number+1}">Next</a></div>')
        def fetch(url):
            from urllib.parse import parse_qs,urlsplit
            number=int(parse_qs(urlsplit(url).query)['page'][0])
            return url,page(number).encode()
        with patch.object(collector,'fetch',side_effect=fetch) as mocked:
            items,_=collector.discover_croatia(country,
                dt.datetime.fromisoformat('2026-10-01T00:00:00+02:00'),
                dt.datetime.fromisoformat('2026-12-09T14:00:00+01:00'))
        self.assertEqual(len(items),19*12+3)
        self.assertEqual(mocked.call_count,21)
        self.assertEqual(len({item['url'] for item in items}),len(items))
        self.assertTrue(all(item['country_code']=='HR' for item in items))

    def test_swiss_published_lead_and_full_body_are_both_retained_once(self):
        page=self.swiss_page(0,1)
        row=page["items"][0]
        row["description"]="<p>The Federal Council approves a response to a concrete risk.</p>"
        row["text"]=["<p>First body paragraph.</p>","<p>Final body paragraph.</p>"]
        def extract():
            with patch.object(collector,"fetch",return_value=("api",json.dumps(page).encode())):
                return collector.discover_switzerland(dict(name="Switzerland",url="archive"),
                                                       self.end-dt.timedelta(days=60),self.end)[0][0]["text"]
        expected="The Federal Council approves a response to a concrete risk. First body paragraph. Final body paragraph."
        self.assertEqual(extract(),expected)
        import hashlib
        with patch.object(collector,"fetch",return_value=("api",json.dumps(page).encode())):
            item=collector.discover_switzerland(dict(name="Switzerland",url="archive"),
                                               self.end-dt.timedelta(days=60),self.end)[0][0]
        self.assertEqual(item["source_text_sha256"],hashlib.sha256(expected.encode()).hexdigest())
        with patch.object(collector,"fetch") as fetch:
            self.assertEqual(collector.article_text(item),expected)
        fetch.assert_not_called()
        item["text"]+=" A changed source."
        with patch.object(collector,"fetch") as fetch:
            with self.assertRaisesRegex(RuntimeError,"cached full source changed"):
                collector.article_text(item)
        fetch.assert_not_called()
        row["text"].insert(0,row["description"])
        self.assertEqual(extract(),expected)

    def test_swiss_incomplete_or_repeated_pages_cannot_pass_as_complete(self):
        first = self.swiss_page(0)
        for second,error in [(dict(offset=50,limit=50,pageResults=170,items=[]),"ended before"),
                             (self.swiss_page(0),"unexpected offset"),
                             (self.swiss_page(50,171),"changed during paging")]:
            with self.subTest(error=error), patch.object(collector,"fetch",side_effect=[
                    ("api",json.dumps(first).encode()),("api",json.dumps(second).encode())]):
                with self.assertRaisesRegex(RuntimeError,error):
                    collector.discover_switzerland(dict(name="Switzerland",url="archive"),
                                                   self.end-dt.timedelta(days=60),self.end)

    def proof(self):
        item={'id':'one','country_code':'US','url':'https://www.whitehouse.gov/releases/2026/11/ai/'}
        row=coverage.coverage_row({'iso2':'US','name':'United States','url':'https://www.whitehouse.gov/news/'},
            [item],coverage.index_records([item]),full=True,start=self.end-dt.timedelta(days=30),end=self.end)
        return item,{'active_country_codes':['US'],'disabled_country_codes':['FR'],'sources':[row]}

    def test_exact_archive_identity_is_required_in_live_records(self):
        item,proof=self.proof();result=verify(proof,{'as_of':self.end.isoformat(),'items':[item]})
        self.assertTrue(result['complete']);self.assertEqual(result['archive_records_checked'],1)
        with self.assertRaisesRegex(ValueError,'absent'):
            verify(proof,{'as_of':self.end.isoformat(),'items':[]})

    def test_live_copy_and_labels_must_match_the_saved_publication(self):
        item,proof=self.proof();snapshot={'as_of':self.end.isoformat(),'items':[{**item,'english_summary':'Correct source-bound copy.'}]}
        self.assertTrue(verify(proof,snapshot,snapshot)['saved_publication_fields_match'])
        with self.assertRaisesRegex(ValueError,'english_summary'):
            verify(proof,{'as_of':snapshot['as_of'],'items':[{**item,'english_summary':'Stale copy.'}]},snapshot)
        with self.assertRaisesRegex(ValueError,'cutoff'):
            verify(proof,{**snapshot,'as_of':'2026-11-25T14:00:00+00:00'},snapshot)

    def test_inaccessible_source_is_partial_not_zero_announcements(self):
        item,proof=self.proof();proof['sources'][0].update(status='source_unverified',error='Timeout')
        result=verify(proof,{'as_of':self.end.isoformat(),'items':[item]})
        self.assertFalse(result['complete']);self.assertEqual(result['verified_country_count'],0)

    def test_false_zero_with_saved_records_cannot_advance_or_pass_verification(self):
        item,proof=self.proof();item['published_at']=self.end.isoformat()
        with self.assertRaisesRegex(RuntimeError,'zero despite saved'):
            coverage.validate_archive_window({'iso2':'US'},[],[item],self.end-dt.timedelta(days=30),self.end,True)
        proof['sources'][0].update(archive_unique_records=0,archive_records=[])
        result=verify(proof,{'as_of':self.end.isoformat(),'items':[item]})
        self.assertFalse(result['complete']);self.assertEqual(result['verified_country_count'],0)

    def test_duplicate_publisher_identity_fails_even_with_different_record_ids(self):
        item,proof=self.proof()
        with self.assertRaisesRegex(ValueError,'Duplicate publisher'):
            verify(proof,{'as_of':self.end.isoformat(),'items':[item,{**item,'id':'two'}]})

    def test_separate_translation_record_cannot_duplicate_a_publisher_language_pair(self):
        item,proof=self.proof()
        alternate='https://www.whitehouse.gov/releases/2026/11/translated/'
        with self.assertRaisesRegex(ValueError,'Duplicate publisher'):
            verify(proof,{'as_of':self.end.isoformat(),'items':[{**item,'source_aliases':[alternate]},
                {**item,'id':'translated','url':alternate}]})

    def test_atomic_checkpoint_saves_preserve_daily_and_private_progress(self):
        with tempfile.TemporaryDirectory() as folder:
            target=Path(folder)/'state.json';state={'last_successful_collection_end':None,
                'source_reconciliations':{'CA':{'policy':coverage.POLICY}},'source_metadata':{'CA':{'a':'proof'}}}
            with patch.object(collector,'STATE',target):
                collector.save_government_checkpoint(state,[{'id':'private','translation_checkpoint':{'chunk':'done'}}],{},True)
            saved=json.loads(target.read_text());self.assertEqual(saved['source_metadata'],state['source_metadata'])
            self.assertEqual(saved['source_reconciliations'],state['source_reconciliations'])
            self.assertEqual(saved['items'][0]['translation_checkpoint'],{'chunk':'done'})


if __name__=='__main__':unittest.main()
