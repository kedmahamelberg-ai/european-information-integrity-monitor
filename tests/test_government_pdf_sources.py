"""Complete linked sources, identity bounds and one-input repair provenance."""
import copy
import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import shutil
import subprocess
import time
import zlib
import unittest
from unittest.mock import patch, Mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import government_pdf_sources as pdf
from government_reviews import source_evidence_fingerprint, PRIVATE_CHECKPOINT_FIELDS

URL='https://www.gov.sm/pub1/EsteriSM/dettaglio_notizia.html?idItem=7fa599e1-0379-4971-8b84-593c31afa662'
DOC='https://www.gov.sm/pub1/EsteriSM/dam/jcr:cd5fa101-e201-4ad9-9deb-f727d7a6c2b4/speech.pdf'
RAW=b'%PDF-fixture'
BODY='This official notice links the complete speech delivered by the Captains Regent.'
SPEECH='The complete speech includes a substantive commitment to democratic oversight of artificial intelligence.'

def html(links):
    return ('<nav>Not source content</nav><div class="col-xs-12 col-sm-8 col-md-8 col-lg-8"><p>'+BODY+'</p>'+
            ''.join('<a href="'+url+'">'+label+'</a>' for url,label in links)+
            '</div><footer>Not source content</footer>').encode()


class CompleteDocumentTests(unittest.TestCase):
    def test_ocr_process_uses_stdin_one_cpu_thread_and_bounded_deadline(self):
        calls=[]
        def run(args,**kw):
            calls.append((args,kw))
            if args[0]=='pdftoppm':Path(args[-1]+'.png').write_bytes(b'PNG')
            return subprocess.CompletedProcess(args,0,stdout=b'Complete original page',stderr=b'')
        with patch.object(pdf.shutil,'which',return_value='/usr/bin/reader'),patch.object(pdf.subprocess,'run',side_effect=run):
            self.assertEqual(pdf.ocr_pdf_page(RAW,1,time.monotonic()+180),'Complete original page')
        ocr=calls[1][1]
        self.assertEqual(ocr['input'],b'PNG');self.assertEqual(ocr['env']['OMP_THREAD_LIMIT'],'1')
        self.assertEqual(ocr['env'].get('PATH'),os.environ.get('PATH'))
        self.assertLessEqual(ocr['timeout'],40);self.assertNotIn('shell',ocr)

    @unittest.skipUnless(shutil.which('pdftoppm') and shutil.which('tesseract')
                         and 'ita' in subprocess.run(['tesseract','--list-langs'],capture_output=True,text=True).stdout.split(),
                         'free Italian OCR is installed by the production/CI document-reader action')
    def test_real_twenty_one_page_official_pdf_recovers_ai_passage_and_final_page(self):
        raw=zlib.decompress(base64.b64decode((ROOT/'tests/fixtures/san-marino-oct1-2026-regents.pdf.zlib.base64').read_text()))
        self.assertEqual(hashlib.sha256(raw).hexdigest(),'4628f013d056b4cbb22669476f518dd93e6362fa7f7e945a71a5ad2cd3d20ab6')
        source,pages,ocr=pdf.read_pdf(raw)
        self.assertEqual(pages,21);self.assertTrue(ocr)
        self.assertIn('intelligenza artificiale',source.lower())
        self.assertIn('dignità',source.lower())
        self.assertIn('intatta e viva, alle generazioni che verranno',source)

    def item(self):
        return {'id':'source','url':URL,'text':'Old short link notice'}

    def fetcher(self,links=None):
        sources={URL:html(links if links is not None else [(DOC,'Complete official speech')]),DOC:RAW}
        return Mock(side_effect=lambda url,**kw:(url,sources[url]))

    def test_notice_is_never_substituted_for_full_speech_and_cache_survives_only_with_body(self):
        item=self.item();fetch=self.fetcher()
        with patch.object(pdf,'read_pdf',return_value=(SPEECH,21,True)):
            source=pdf.read_san_marino(item,fetch,exclusions={})
        self.assertIn(SPEECH,source);self.assertNotIn('Not source content',source)
        self.assertEqual(fetch.call_count,2)
        self.assertEqual(item['source_documents'][0]['pages'],21)
        pdf.read_san_marino(item,Mock(side_effect=AssertionError('unexpected fetch')))
        item.pop('text');fetch=self.fetcher()
        with patch.object(pdf,'read_pdf',return_value=(SPEECH,21,True)):
            self.assertIn(SPEECH,pdf.read_san_marino(item,fetch,exclusions={}))
        self.assertEqual(fetch.call_count,2)

    def test_absent_saved_text_refetches_and_document_failure_is_atomic(self):
        item=self.item();item.pop('text');before=copy.deepcopy(item)
        with patch.object(pdf,'read_pdf',side_effect=RuntimeError('unreadable page')):
            with self.assertRaises(RuntimeError):pdf.read_san_marino(item,self.fetcher(),exclusions={})
        self.assertEqual(item,before)

    def test_unknown_unlabelled_pdf_is_held_and_exact_legacy_exclusion_checks_bytes(self):
        links=[(DOC,',')];item=self.item();before=copy.deepcopy(item)
        with self.assertRaisesRegex(RuntimeError,'Unlabelled'):
            pdf.read_san_marino(item,self.fetcher(links),exclusions={})
        proof={URL:{DOC:{'reason':'Different source-reviewed occasion','pdf_sha256':hashlib.sha256(RAW).hexdigest()}}}
        pdf.read_san_marino(item,self.fetcher(links),exclusions=proof)
        self.assertEqual(item['source_documents'],[])
        self.assertEqual(item['source_ignored_documents'][0]['pdf_sha256'],hashlib.sha256(RAW).hexdigest())
        item=before;proof[URL][DOC]['pdf_sha256']='0'*64
        with self.assertRaisesRegex(RuntimeError,'identity changed'):
            pdf.read_san_marino(item,self.fetcher(links),exclusions=proof)
        self.assertEqual(item,before)

    def test_unapproved_origin_and_different_article_or_document_redirect_are_held(self):
        with self.assertRaisesRegex(RuntimeError,'non-PDF'):
            pdf.read_san_marino(self.item(),self.fetcher([(DOC.replace('.pdf','.docx'),'Speech')]),exclusions={})
        for unsafe in ('https://example.com/speech.pdf',DOC.replace('/speech.pdf','/../speech.pdf'),DOC+'?download=1'):
            with self.subTest(unsafe=unsafe),self.assertRaises(RuntimeError):
                pdf.read_san_marino(self.item(),self.fetcher([(unsafe,'Speech')]),exclusions={})
        fetch=self.fetcher();fetch.side_effect=lambda url,**kw:(URL.replace('7fa599e1','8fa599e1'),html([]))
        with self.assertRaisesRegex(RuntimeError,'different source identity'):pdf.read_san_marino(self.item(),fetch)
        fetch=self.fetcher();fetch.side_effect=lambda url,**kw:(url,html([(DOC,'Speech')])) if url==URL else (DOC.replace('cd5fa101','ad5fa101'),RAW)
        with self.assertRaisesRegex(RuntimeError,'another document'):pdf.read_san_marino(self.item(),fetch,exclusions={})

    def test_multiple_documents_are_all_read_once_and_bounds_hold_without_partial_update(self):
        second=DOC.replace('cd5fa101','ad5fa101');fetch=self.fetcher([(DOC,'First speech'),(DOC,'First speech'),(second,'Second speech')])
        fetch.side_effect=lambda url,**kw:(url,html([(DOC,'First speech'),(DOC,'First speech'),(second,'Second speech')]) if url==URL else RAW)
        with patch.object(pdf,'read_pdf',return_value=(SPEECH,21,False)) as reader:
            item=self.item();pdf.read_san_marino(item,fetch,exclusions={})
        self.assertEqual(reader.call_count,2);self.assertEqual(len(item['source_documents']),2)
        for limit in ('MAX_TOTAL_PAGES','MAX_SOURCE_CHARS','MAX_TOTAL_BYTES','MAX_DOCUMENTS'):
            item=self.item();before=copy.deepcopy(item)
            with patch.object(pdf,limit,0),patch.object(pdf,'read_pdf',return_value=(SPEECH,21,False)):
                with self.assertRaises(RuntimeError):pdf.read_san_marino(item,self.fetcher(),exclusions={})
            self.assertEqual(item,before)

    def test_bad_text_encoding_uses_all_pages_and_does_not_accept_incomplete_ocr(self):
        pages=[Mock(extract_text=Mock(return_value='\ufffd'*45)),Mock(extract_text=Mock(return_value='Good native Italian source text. '*4))]
        reader=Mock(is_encrypted=False,pages=pages);engine=Mock(return_value='Recovered native source page with every sentence intact. '*4)
        with patch('pypdf.PdfReader',return_value=reader):
            source,count,used=pdf.read_pdf(RAW,ocr=engine)
            self.assertTrue(used);self.assertEqual(count,2);self.assertEqual(engine.call_args.args[1],1)
            self.assertIn('Good native Italian',source)
            with self.assertRaises(RuntimeError):pdf.read_pdf(RAW,ocr=lambda *args:'unreadable')
        for raw in (b'not a PDF',b'%PDF'+b'x'*pdf.MAX_PDF_BYTES):
            with self.assertRaises(RuntimeError):pdf.read_pdf(raw)
        with patch('pypdf.PdfReader',return_value=Mock(is_encrypted=True)):
            with self.assertRaises(RuntimeError):pdf.read_pdf(RAW)


class ApprovedRepairTests(unittest.TestCase):
    def fixture(self):
        item={'id':'one','url':URL,'title':'Official ceremony','published_date':'2026-10-01',
              'classification_status':'provisional','source_text_chars':462,'topics':[],
              'ai_announcement':{'status':'excluded','reason':'no_ai_in_saved_monitor_record'}}
        docs=[{'url':DOC,'pdf_sha256':hashlib.sha256(RAW).hexdigest()}]
        repair={'id':'one','source_url':URL,'source_evidence_fingerprint':source_evidence_fingerprint(item),'documents':docs}
        def reader(staged):
            staged.update(text=SPEECH,source_text_sha256=hashlib.sha256(SPEECH.encode()).hexdigest(),
                          source_documents=copy.deepcopy(docs),source_extraction_version=pdf.POLICY)
            return SPEECH
        return item,repair,reader

    def test_one_new_input_is_staged_and_never_replayed_after_success_or_failure(self):
        item,repair,reader=self.fixture();items={'one':item}
        self.assertEqual(pdf.stage_approved_repairs(items,[repair],reader),['one'])
        self.assertEqual(item['classification_status'],'pending_classification')
        self.assertTrue(item['source_revision_pending']);self.assertEqual(item['ai_announcement']['status'],'unverified')
        for status in ('provisional','needs_review','pending_classification'):
            item['classification_status']=status;item['classification_error']='Saved provider denial'
            self.assertEqual(pdf.stage_approved_repairs(items,[repair],Mock(side_effect=AssertionError('replay'))),[])
        self.assertEqual(pdf.stage_approved_repairs({},[repair],reader),[])

    def test_changed_evidence_protected_reviews_and_private_holds_cannot_be_reset(self):
        for key,value in [('human_reviewed',True),('source_reviewed',True),('title','Changed source'),
                          ('classification_status','needs_review'),('source_revision_pending',True),
                          ('classification_error','Saved rejection'),('withhold_reason','Source hold'),
                          ('classification_failure_history',[{'request':'prior rejected input'}]),
                          *[(key,{'saved':'original hold'}) for key in PRIVATE_CHECKPOINT_FIELDS]]:
            item,repair,reader=self.fixture();item[key]=value;before=copy.deepcopy(item)
            with self.subTest(key=key),self.assertRaises(RuntimeError):pdf.stage_approved_repairs({'one':item},[repair],reader)
            self.assertEqual(item,before)

    def test_changed_pdf_and_reader_failure_leave_saved_record_unchanged(self):
        item,repair,reader=self.fixture();repair['documents'][0]['pdf_sha256']='0'*64;before=copy.deepcopy(item)
        def changed(staged):
            reader(staged);staged['source_documents'][0]['pdf_sha256']='1'*64;return SPEECH
        with self.assertRaisesRegex(RuntimeError,'bytes changed'):pdf.stage_approved_repairs({'one':item},[repair],changed)
        self.assertEqual(item,before)
        with self.assertRaises(RuntimeError):pdf.stage_approved_repairs({'one':item},[repair],Mock(side_effect=RuntimeError('missing PDF')))
        self.assertEqual(item,before)

    def test_manifest_is_one_exact_reviewed_source_and_all_four_documents(self):
        repairs=json.loads((ROOT/'data/government_document_repairs.json').read_text())
        self.assertEqual([x['id'] for x in repairs],['786c0596ca5c9ec29aba'])
        self.assertEqual(len(repairs[0]['documents']),4)
        self.assertEqual(len({d['pdf_sha256'] for d in repairs[0]['documents']}),4)
        workflow=(ROOT/'.github/workflows/government-news.yml').read_text()
        self.assertIn("'data/government_pdf_exclusions.json'",workflow)


if __name__=='__main__':unittest.main()
