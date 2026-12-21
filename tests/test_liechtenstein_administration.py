import copy
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from government_reviews import administration_terms, apply_confirmed_corrections


class AdministrationTests(unittest.TestCase):
    def test_translation_and_quote_agree(self):
        source = 'Büros der Landesverwaltung'
        phrase = 'Offices of the cantonal administration'
        fields = {'english_translation':phrase+'.', 'viewpoints':[{'evidence_quote':phrase}]}
        result = administration_terms('LI',source,fields)
        self.assertEqual(result['english_translation'],'Offices of the National Administration.')
        self.assertIn(result['viewpoints'][0]['evidence_quote'],result['english_translation'])
        self.assertEqual(administration_terms('LI',source,result),result)
        for country,text in [('CH',source),('LI','Kantonsverwaltung'),('LI',source+' und der Schweizer Kantone')]:
            self.assertEqual(administration_terms(country,text,fields),fields)

    def test_reviewed_holiday_notice(self):
        review = json.loads((Path(__file__).resolve().parents[1] /
            'data/government_corrections.d/2026-12-21-liechtenstein-administration.json').read_text())[0]
        row = dict(id=review['id'],country_code='LI',url=review['source_url'],
            title='Öffnungszeiten der Landesverwaltung während der Feiertage',
            published_at='2026-12-20T23:00:00+00:00',source_text_chars=479,translated_text_chars=492,
            classification_status='provisional',**copy.deepcopy(review['copy_before']))
        for key in ('human_reviewed','source_reviewed','source_revision_pending','model_evaluation_hold','withhold_reason'):
            self.assertFalse(apply_confirmed_corrections([dict(row,**{key:True})],[review])[0])
        for key in ('ticker_message','url','text','source_text_sha256'):
            self.assertFalse(apply_confirmed_corrections([dict(row,**{key:'changed'})],[review])[0])
        for public in (False,True):
            self.assertEqual(apply_confirmed_corrections([row],[review],public=public),([row['id']],[]))
            self.assertNotIn('cantonal',json.dumps(row).lower())
            self.assertIn('National Administration',row['viewpoints'][0]['evidence_quote'])
