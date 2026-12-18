import datetime as dt
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import collect_government_news as collector
from government_source_identities import REGISTRY
from government_coverage import publisher_identity, reconcile_coverage_ids
from government_reviews import apply_confirmed_corrections,source_evidence_fingerprint
from verify_government_source_coverage import verify


class PublisherIdentityTests(unittest.TestCase):
    def setUp(self):
        self.rows = json.loads(REGISTRY.read_text())['identities']

    def test_model_source_access_diagnostics_cannot_be_public_summaries(self):
        self.assertTrue(collector.summary_reports_source_access("The source’s final project entry is incomplete."))
        self.assertTrue(collector.summary_reports_source_access('No press release was provided.'))
        self.assertFalse(collector.summary_reports_source_access('Canada will reject incomplete funding applications.'))
        self.assertFalse(collector.summary_reports_source_access('The government announced funding for 45 AI companies.'))

    def test_canada_revised_advisory_merges_to_current_source_in_either_order(self):
        old='https://www.canada.ca/en/innovation-science-economic-development/news/2026/12/minister-joly-to-announce-support-for-canadas-automobile-industry.html'
        new=old.replace('industry.html','industry0.html')
        old_fr='https://www.canada.ca/fr/innovation-sciences-developpement-economique/nouvelles/2026/12/la-ministre-joly-annoncera-un-soutien-a-lindustrie-automobile-canadienne.html'
        new_fr=old_fr.replace('canadienne.html','canadienne0.html')
        previous={'id':'9dcc9def8006dda12527','country_code':'CA','url':old,
                  'classification_status':'provisional','published_date':'2026-12-03',
                  'english_summary':'Old advisory timing.','source_text_sha256':'old-hash',
                  'source_aliases':[old_fr]}
        current={'id':'e1d3575917fc015401ba','country_code':'CA','url':new,
                 'classification_status':'provisional','published_date':'2026-12-04',
                 'english_summary':'Current advisory timing.','source_text_sha256':'new-hash',
                 'source_aliases':[new_fr]}
        self.assertEqual(collector.source_record_id(old), previous['id'])
        self.assertEqual(collector.source_record_id(new), previous['id'])
        self.assertEqual(collector.canonical_source_url(old_fr), new_fr)
        for order in ([previous,current],[current,previous]):
            merged=list(collector.canonical_government_items(order).values())
            self.assertEqual(len(merged),1)
            row=merged[0]
            self.assertEqual(row['id'],previous['id'])
            self.assertEqual(row['url'],new)
            self.assertEqual(row['published_date'],'2026-12-04')
            self.assertEqual(row['english_summary'],current['english_summary'])
            self.assertEqual(row['source_text_sha256'],current['source_text_sha256'])
            self.assertEqual(row['source_aliases'],sorted([old,old_fr,new_fr]))
            self.assertEqual(list(collector.canonical_government_items(merged).values()),merged)
        distinct={**current,'id':'distinct','url':new.replace('industry0.html','industry1.html')}
        self.assertEqual(len(collector.canonical_government_items([current,distinct])),2)

    def test_canada_revised_advisory_does_not_replace_owner_review(self):
        old='https://www.canada.ca/en/innovation-science-economic-development/news/2026/12/minister-joly-to-announce-support-for-canadas-automobile-industry.html'
        new=old.replace('industry.html','industry0.html')
        reviewed={'id':'9dcc9def8006dda12527','country_code':'CA','url':old,
                  'human_reviewed':True,'classification_status':'human_reviewed',
                  'english_summary':'Owner reviewed copy.'}
        current={'id':'e1d3575917fc015401ba','country_code':'CA','url':new,
                 'classification_status':'provisional','english_summary':'Model copy.'}
        for order in ([reviewed,current],[current,reviewed]):
            row=next(iter(collector.canonical_government_items(order).values()))
            self.assertEqual(row['id'],reviewed['id'])
            self.assertEqual(row['english_summary'],reviewed['english_summary'])

    def test_spanish_observer_release_moves_into_year_directory(self):
        from government_source_identities import ES_OBSERVER_LEGACY as old, ES_OBSERVER_CURRENT as new
        first = dict(country_code="ES", url=old, id="e37c07a9bff67dedf3fe",
                     classification_status="provisional", english_summary="Old")
        moved = dict(first, url=new, id="259a108309b7d1a099f0", english_summary="Current")
        self.assertEqual(publisher_identity("ES", old), publisher_identity("ES", new))
        for url in (old, new):
            self.assertEqual(collector.source_record_id(url), first["id"])
        for rows in ([first, moved], [moved, first]):
            merged = collector.canonical_government_items(rows)
            self.assertEqual(list(merged), [first["id"]])
            row = merged[first["id"]]
            self.assertEqual((row["url"], row["source_aliases"]), (new, [old]))
            self.assertEqual(row["english_summary"], "Current")
            self.assertEqual(collector.canonical_government_items([row]), merged)
            reviewed = [dict(r, human_reviewed=True) if r is first else r for r in rows]
            self.assertEqual(collector.canonical_government_items(reviewed)[first["id"]]["english_summary"], "Old")
        other = old.replace("041126-", "051126-")
        self.assertEqual(collector.canonical_source_url(other), other)

    def test_every_verified_rename_keeps_the_original_record_id(self):
        for row in self.rows:
            with self.subTest(id=row['id']):
                for url in [row['preferred_url'], *row['aliases']]:
                    self.assertEqual(collector.source_record_id(url), row['id'])
                    self.assertEqual(collector.source_record_id(url+'/'), row['id'])
                    self.assertEqual(publisher_identity('IS', url), publisher_identity('IS', row['preferred_url']))

    def test_merge_preserves_owner_copy_and_source_binding_in_either_order(self):
        row = self.rows[0]
        approved = {'id':row['id'], 'country_code':'IS', 'url':row['preferred_url'],
            'human_reviewed':True, 'classification_status':'provisional',
            'english_summary':'Owner approved wording.', 'source_text_sha256':'approved-hash'}
        duplicate = {'id':'duplicate', 'country_code':'IS', 'url':row['aliases'][0],
            'classification_status':'provisional', 'english_summary':'A new model answer.'}
        for order in ([approved, duplicate], [duplicate, approved]):
            merged = list(collector.canonical_government_items(order).values())
            self.assertEqual(len(merged), 1)
            for key, value in approved.items():
                self.assertEqual(merged[0][key], value)
            self.assertEqual(merged[0]['source_aliases'], row['aliases'])

    def test_unverified_date_and_title_similarities_remain_distinct(self):
        base='https://www.stjornarradid.is/efst-a-baugi/frettir/stok-frett/'
        rows=[{'url':base+'2026-11-19', 'title':'Same title'},
              {'url':base+'2026-11-19-different-article', 'title':'Same title'}]
        self.assertEqual(len(collector.canonical_government_items(rows)), 2)

    def test_legacy_doi_release_keeps_owner_id_and_judgment_with_current_citation(self):
        old='https://www.gov.mt/en/Government/DOI/Press%20Releases/Pages/2026/10/07/PR261650.aspx'
        new='https://departmentofinformation.gov.mt/press-release/2026/pr261650'
        owner={'id':'owner-original-id','country_code':'MT','url':old,'human_reviewed':True,
               'classification_status':'human_reviewed','topics':['cyber'],'english_summary':'Owner wording.'}
        model={'id':'new-model-id','country_code':'MT','url':new,'classification_status':'provisional','topics':[]}
        correction={'id':owner['id'],'source_evidence_fingerprint':source_evidence_fingerprint(owner),
                    'topics':['cyber'],'english_summary':'Owner wording.'}
        for order in ([owner,model],[model,owner]):
            result=list(collector.canonical_government_items(order).values())
            self.assertEqual(len(result),1)
            # An owner-signed original ID takes precedence in either order.
            self.assertEqual(result[0]['id'],owner['id'])
            self.assertEqual(result[0]['url'],new)
            self.assertEqual(result[0]['topics'],['cyber'])
            self.assertEqual(result[0]['english_summary'],'Owner wording.')
            self.assertIn(old,result[0]['source_aliases'])
            self.assertEqual(apply_confirmed_corrections(result,[correction])[1],[])
            again=list(collector.canonical_government_items(result).values())
            self.assertEqual(again[0]['id'],owner['id'])

    def test_legacy_release_year_must_match_the_printed_number(self):
        old='https://www.gov.mt/en/Government/DOI/Press%20Releases/Pages/2025/10/07/PR261650.aspx'
        new='https://departmentofinformation.gov.mt/press-release/2026/pr261650'
        self.assertNotEqual(publisher_identity('MT',old),publisher_identity('MT',new))

    def test_legacy_id_is_retained_when_publication_order_changes(self):
        old={'id':'original-id','country_code':'MT','classification_status':'provisional',
             'url':'https://www.gov.mt/en/Government/DOI/Press%20Releases/Pages/2026/10/07/PR261650.aspx',
             'topics':[],'english_summary':'Retained original copy.'}
        new={'id':'duplicate-id','country_code':'MT','classification_status':'provisional',
             'url':'https://departmentofinformation.gov.mt/press-release/2026/pr261650',
             'topics':['artificial_intelligence'],'english_summary':'Another model answer.'}
        for rows in ([old,new],[new,old]):
            merged=list(collector.canonical_government_items(rows).values())
            self.assertEqual([x['id'] for x in merged],['original-id'])
            self.assertEqual(merged[0]['url'],new['url'])
            self.assertEqual(merged[0]['topics'],old['topics'])
            self.assertEqual(merged[0]['english_summary'],old['english_summary'])

    def test_alias_merge_rebinds_archive_proof_and_verifier_detects_reintroduced_duplicate(self):
        row=self.rows[0]
        old={'id':row['id'], 'country_code':'IS', 'url':row['preferred_url']}
        record={'url':row['aliases'][0], 'id':'new-alias-id'}
        report={'active_country_codes':['IS'], 'sources':[{'country_code':'IS', 'status':'complete',
            'source_url':'https://www.stjornarradid.is/efst-a-baugi/frettir/',
            'archive_unique_records':1, 'archive_records':[record]}]}
        reconcile_coverage_ids(report, [old])
        self.assertEqual(record['id'], old['id'])
        snapshot={'as_of':'2026-11-26T18:00:00Z', 'items':[old]}
        self.assertTrue(verify(report, snapshot)['complete'])
        snapshot['items'].append({**old,'id':'new-alias-id','url':row['aliases'][0]})
        with self.assertRaisesRegex(ValueError, 'Duplicate publisher'):
            verify(report, snapshot)


if __name__=='__main__':
    unittest.main()
