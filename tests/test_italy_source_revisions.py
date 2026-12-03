import datetime as dt,hashlib,sys,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import collect_government_news as c
class ItalyRevisionTests(unittest.TestCase):
 def test_original_metadata_wins_over_visible_update_date(self):
  raw=('<meta property="article:published_time" content="2026-12-02T21:17:53+01:00">'
       '<meta property="article:modified_time" content="2026-12-03T13:51:41+01:00">'
       '<div class="field-name-body"><p>The cabinet meeting has concluded and the minister explained the approved measures.</p></div>').encode()
  with patch.object(c,'fetch',return_value=('url',raw)):
   m=c.italy_article_metadata('https://www.governo.it/it/articolo/example/1')
  self.assertEqual(m['published_date'],'2026-12-02');self.assertEqual(m['publication_precision'],'instant')
  self.assertEqual(m['source_text_sha256'],hashlib.sha256(m['text'].encode()).hexdigest())
 def test_changed_source_reuses_id_and_queues_only_new_evidence(self):
  previous={'id':'same','country_code':'IT','source_text_chars':40,'topics':['cyber'],'classification_status':'provisional'}
  item={'id':'same','country_code':'IT','text':'x'*80,'source_text_sha256':'new'}
  self.assertTrue(c.reconcile_italy_revision(previous,item));self.assertEqual(previous['id'],'same')
  self.assertNotIn('topics',previous);self.assertEqual(previous['classification_status'],'pending_classification')
  self.assertFalse(c.reconcile_italy_revision(previous,item))
 def test_reviewed_copy_is_never_overwritten_by_changed_source(self):
  for flag in ['human_reviewed','source_reviewed']:
   previous={'id':'same',flag:True,'source_text_sha256':'old','topics':['cyber'],'english_summary':'Approved copy'}
   item={'id':'same','country_code':'IT','text':'x'*80,'source_text_sha256':'new'}
   self.assertFalse(c.reconcile_italy_revision(previous,item));self.assertEqual(previous['topics'],['cyber'])
   self.assertEqual(previous['english_summary'],'Approved copy');self.assertTrue(previous['source_revision_pending'])
 def test_unchanged_legacy_source_does_not_trigger_a_model_retry(self):
  previous={'id':'same','source_text_chars':80,'classification_status':'provisional'}
  self.assertFalse(c.reconcile_italy_revision(previous,{'country_code':'IT','text':'x'*80,'source_text_sha256':'known'}))
  self.assertEqual(previous['classification_status'],'provisional')
