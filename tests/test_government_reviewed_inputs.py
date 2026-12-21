import copy
import hashlib
import unittest
from unittest.mock import patch
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_government_news as c
from government_reviewed_inputs import complete_assignment, digest, stage_inputs


class ReviewedInputTests(unittest.TestCase):
    def test_append_assignment_once_without_contacts_or_links(self):
        article = 'The government commissioned airport services for next year.'
        block = '<h2>Uppdraget avser följande flygplatser:</h2><ul class="list--compact"><li>Åre</li><li>Malmö</li></ul>'
        extra = '<h2>Presskontakt</h2><ul class="list--compact"><li>Contact</li></ul>'
        body = '<p class="has-wordExplanation">'+article+'</p>'+block*2+extra
        with patch.object(c,'fetch',return_value=('',body.encode())):
            self.assertEqual(c.article_text(dict(country_code='SE',url='https://www.regeringen.se/test/')),
                             article+' Uppdraget avser följande flygplatser: Åre; Malmö')
        self.assertEqual(complete_assignment(extra,article),article)
        self.assertEqual(complete_assignment(block,article+' Uppdraget avser följande flygplatser: Åre Malmö'),
                         article+' Uppdraget avser följande flygplatser: Åre Malmö')

    def test_review_is_bound_to_failed_input_and_preserves_pending_request(self):
        text = 'The ministry announced disaster relief for families. '*10
        key = c.publisher_english_summary_key(text)
        summary = 'The ministry announced disaster relief for families.'
        row = dict(id='sample',url='https://english.www.gov.cn/news/test',text=text,
                   english_translation=text,translation_checkpoint={key:{'pending':True}},
                   classification_status='needs_review',classification_error='unsupported_generated_copy_artifact',
                   classification_diagnostics=dict(stage='summary',source_text=text,
                       request={},request_sha256=digest({}),rejected_output={'short_english_summary':'word '*46},
                       copy_issues=[{'field':'short_english_summary','artifact':'summary_exceeds_45_words'}]))
        review = dict(id='sample',review_origin='source_reviewed_agent',url=row['url'],
                      input_sha256=digest(row),summary=summary)
        for field in ('human_reviewed','source_reviewed','withhold_reason','model_evaluation_hold'):
            self.assertFalse(stage_inputs({'sample':dict(row,**{field:True})},[review],None))
        self.assertFalse(stage_inputs({'sample':dict(row,text='changed')},[review],None))
        before = copy.deepcopy(row)
        self.assertEqual(stage_inputs({'sample':row},[review],None),['sample'])
        self.assertFalse(stage_inputs({'sample':row},[review],None))
        cp = row['translation_checkpoint']
        self.assertEqual(cp['source_bound_rejected_translation_previous']['original_checkpoint'],before['translation_checkpoint'])
        with patch.object(c,'ask_openai',side_effect=AssertionError):
            self.assertEqual(c.summarize_publisher_english(text,cp),summary)

    def test_legislative_annex_preserves_published_decision(self):
        article = 'The government announced a preparedness law.'
        block = '<h2>Ny lag om beredskap</h2><ul class="list--compact"><li>Första.</li><li>Andra.</li></ul>'
        full = complete_assignment(block,article)
        self.assertEqual(full, article+' Ny lag om beredskap Första. Andra.')
        row = dict(id='sample',country_code='SE',url='https://www.regeringen.se/test/',
                   classification_status='provisional',topics=['civil_protection'],
                   source_text_chars=len(article),ai_announcement={'status':'excluded'})
        review = dict(id='sample',review_origin='source_reviewed_agent',url=row['url'],
                      input_sha256=digest(row),full_translation='Translated text. '*24,
                      revised_sha256=hashlib.sha256(full.encode()).hexdigest())
        self.assertFalse(stage_inputs({'sample':row},[review],lambda _:article))
        self.assertEqual(stage_inputs({'sample':row},[review],lambda _:full),['sample'])
        self.assertEqual(row['source_text_chars'],len(full))
        self.assertEqual(row['classification_status'],'provisional')
        self.assertEqual(row['topics'],['civil_protection'])
        self.assertFalse(stage_inputs({'sample':row},[review],lambda _:full))
