import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import collect_government_news as collector
from government_reviews import apply_confirmed_corrections


class GreekArticleBoundaryTests(unittest.TestCase):
    def test_malformed_paragraph_and_changing_views_do_not_pollute_source(self):
        item={'country_code':'GR','id':'sample','url':'https://media.gov.gr/sample/'}
        article='<div class="entry-content"><p>First substantive paragraph about democratic rights and journalism.</p><p>Final article sentence.<p><div class="post-views"><span>COUNT</span></div></p></div><div>Tags and related article</div>'
        for count in ['8','932']:
            with patch.object(collector,'fetch',return_value=('',article.replace('COUNT',count).encode())):
                self.assertEqual(collector.article_text(item),'First substantive paragraph about democratic rights and journalism. Final article sentence.')

    def test_source_review_does_not_override_signed_human_classification(self):
        corrections=json.loads((ROOT/'data/government_corrections.json').read_text())
        correction=next(x for x in corrections if x['id']=='6cd0b4437ab11eee529c')
        row={'id':correction['id'],'human_reviewed':True,'topics':[]}
        self.assertEqual(apply_confirmed_corrections([row],[correction]),([],[row['id']]))
        self.assertEqual(row['topics'],[])
