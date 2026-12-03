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

class ItalyFullCommuniqueTests(unittest.TestCase):
 notice='https://www.governo.it/it/articolo/consiglio-dei-ministri-n-200/33184'
 full='https://www.governo.it/it/articolo/comunicato-stampa-del-consiglio-dei-ministri-n-200/33190'
 def notice_html(self,link=None):
  return ('<meta property="article:published_time" content="2026-11-25T11:01:21+01:00">'
   '<div class="field-name-body"><p>Si è svolta la riunione del Consiglio dei Ministri. Nel comunicato stampa i provvedimenti approvati.</p></div>'
   '<aside><a href="'+(link or self.full)+'">Comunicato <em>stampa</em></a></aside>').encode()
 def complete(self,number='200'):
  return ('<meta property="article:published_time" content="2026-11-25T18:54:05+01:00"><h1>Comunicato stampa del Consiglio dei Ministri n. '+number+'</h1><div class="field-name-body">'
          '<p>Il Consiglio dei Ministri ha approvato una riforma della protezione civile e misure di sicurezza informatica.</p></div>').encode()
 def test_metadata_and_classifier_read_the_linked_full_body_and_keep_notice_date(self):
  def read(url,**kwargs):return url,self.notice_html() if url==self.notice else self.complete()
  with patch.object(c,'fetch',side_effect=read):
   metadata=c.italy_article_metadata(self.notice)
   row={'id':'stable','url':self.notice,'country_code':'IT'};text=c.article_text(row)
  self.assertIn('sicurezza informatica',text);self.assertEqual(text,metadata['text'])
  self.assertEqual(metadata['published_at'],'2026-11-25T17:54:05+00:00')
  self.assertEqual(metadata['original_notice_published_at'],'2026-11-25T10:01:21+00:00')
  self.assertEqual(metadata['full_source_url'],self.full);self.assertEqual(row['url'],self.notice)
  self.assertEqual(row['id'],'stable');self.assertIn(self.full,row['source_aliases'])
  self.assertIs(c.match_record({'url':self.full,'country_code':'IT'},c.index_records([row])),row)
 def test_unavailable_full_source_is_not_silently_classified_as_short_notice(self):
  with patch.object(c,'fetch',side_effect=TimeoutError()):
   with self.assertRaisesRegex(RuntimeError,'short notice withheld'):c.italy_complete_article(self.notice_html(),self.notice)
 def test_wrong_document_identity_is_rejected(self):
  with patch.object(c,'fetch',return_value=(self.full,self.complete('201'))):
   with self.assertRaisesRegex(RuntimeError,'title does not match'):c.italy_complete_article(self.notice_html(),self.notice)
 def test_external_lookalike_is_rejected_without_fetching(self):
  with patch.object(c,'fetch') as fetch:
   with self.assertRaisesRegex(RuntimeError,'left the official source'):c.italy_complete_article(self.notice_html(self.full.replace('www.governo.it','example.com')),self.notice)
   fetch.assert_not_called()
 def test_missing_matching_document_does_not_pass_as_complete(self):
  with self.assertRaisesRegex(RuntimeError,'without a matching'):c.italy_complete_article(self.notice_html(self.full.replace('n-200','n-201')),self.notice)
 def test_unrelated_notice_without_explicit_document_reference_stays_a_notice(self):
  raw=b'<div class="field-name-body">The cabinet met at Palazzo Chigi and the minister then held a press conference.</div>'
  text,full,published=c.italy_complete_article(raw,self.notice)
  self.assertIsNone(full);self.assertIn('press conference',text)

class ItalyCompletedTranslationTests(unittest.TestCase):
 def correction(self):
  import json
  rows=json.loads((Path(__file__).resolve().parents[1]/'data/government_corrections.json').read_text())
  return next(row for row in rows if row['id']=='83570562038b2182027a')
 def test_completed_translation_retains_the_full_source_evidence(self):
  row=self.correction();evidence=row['translation_evidence'];text=evidence['english_translation']
  self.assertTrue(row['translation_complete'])
  self.assertEqual(len(text),row['translated_text_chars'])
  self.assertEqual(hashlib.sha256(text.encode()).hexdigest(),evidence['translation_sha256'])
  self.assertEqual(evidence['source_text_sha256'],row['source_text_sha256'])
  self.assertEqual(evidence['source_url'],row['full_source_url'])
  self.assertIn('Employees are entitled to know the general operating criteria',text)
  self.assertIn('REGIONAL LAWS',text);self.assertTrue(text.rstrip().endswith('The Council of Ministers ended at 12:49.'))
 def test_translation_repair_accepts_both_saved_evidence_versions_and_is_idempotent(self):
  from government_reviews import apply_confirmed_corrections,source_evidence_fingerprint
  row=self.correction()
  base={'id':row['id'],'url':row['source_url'],'title':'Consiglio dei Ministri n. 201'}
  # The old checkpoint still contains the short notice; the current live record
  # contains the complete Italian source without a completed English translation.
  for metadata in [dict(published_at='2026-12-01T23:00:00+00:00',source_text_chars=204,translated_text_chars=165),
                   dict(published_at=row['published_at'],source_text_chars=row['source_text_chars'],translated_text_chars=0)]:
   item={**base,**metadata}
   self.assertIn(source_evidence_fingerprint(item),[row['source_evidence_fingerprint'],row['source_evidence_fingerprint_alias']])
   self.assertEqual(apply_confirmed_corrections([item],[row]),([row['id']],[]))
   self.assertEqual(source_evidence_fingerprint(item),row['source_evidence_fingerprint_after'])
   self.assertEqual(apply_confirmed_corrections([item],[row]),([row['id']],[]))
   self.assertEqual(item['topics'],['artificial_intelligence']);self.assertFalse(item['human_reviewed'])
