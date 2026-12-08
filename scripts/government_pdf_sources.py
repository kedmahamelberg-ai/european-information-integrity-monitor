"""Read complete official San Marino articles and their labelled PDF speeches.

No model calls. Never substitute the link list for the attached documents.
"""
from __future__ import annotations
import concurrent.futures
import hashlib
from html.parser import HTMLParser
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
from urllib.parse import urljoin, urlsplit, parse_qsl, unquote

POLICY='san-marino-complete-official-documents-v1'
MAX_DOCUMENTS=8
MAX_PDF_BYTES=8_000_000
MAX_TOTAL_BYTES=32_000_000
MAX_PAGES=40
MAX_TOTAL_PAGES=80
MAX_SOURCE_CHARS=75_000
_VOID={'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}


def official_document(url):
    p=urlsplit(url)
    if (p.scheme!='https' or p.hostname not in {'www.gov.sm','www.esteri.sm'}
            or p.username or p.password or p.port not in (None,443) or p.query or p.fragment
            or '..' in unquote(p.path).split('/')):
        return None
    m=re.fullmatch(r'/pub[12]/EsteriSM/dam/jcr:([a-f0-9-]{36})/[^/]+\.pdf',p.path,re.I)
    return m[1].lower() if m else None


def official_article(url):
    p=urlsplit(url);values=dict(parse_qsl(p.query))
    return (p.scheme=='https' and p.hostname=='www.gov.sm' and not p.username
            and not p.password and p.port in (None,443) and not p.fragment
            and p.path=='/pub1/EsteriSM/dettaglio_notizia.html'
            and set(values)=={'idItem'} and re.fullmatch(r'[a-f0-9-]{36}',values['idItem'],re.I))


class ArticleBody(HTMLParser):
    def __init__(self):
        super().__init__();self.depth=0;self.found=False;self.skip=0
        self.parts=[];self.links=[];self.anchor=None
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=='div':
            if self.depth:self.depth+=1
            elif not self.found and {'col-xs-12','col-sm-8','col-md-8','col-lg-8'}<=set(a.get('class','').split()):
                self.depth=1;self.found=True
        if not self.depth:return
        if tag in {'script','style','nav','aside','footer'}:self.skip+=1
        if tag=='a' and not self.skip:self.anchor=[a.get('href',''),'']
    def handle_data(self,value):
        if self.depth and not self.skip:
            if value.strip():self.parts.append(value.strip())
            if self.anchor is not None:self.anchor[1]+=value
    def handle_endtag(self,tag):
        if not self.depth:return
        if tag=='a' and self.anchor is not None:
            self.links.append(self.anchor);self.anchor=None
        if tag in {'script','style','nav','aside','footer'}:self.skip=max(0,self.skip-1)
        if tag=='div':self.depth-=1


def clean_page(text,number):
    lines=text.strip().splitlines()
    if lines and lines[0].strip()==str(number):lines.pop(0)
    if lines and lines[-1].strip()==str(number):lines.pop()
    return ' '.join(unicodedata.normalize('NFKC','\n'.join(lines)).split())


def ocr_pdf_page(pdf,page,deadline):
    """Use free local Italian OCR only when the PDF's text encoding is broken."""
    if not shutil.which('pdftoppm') or not shutil.which('tesseract'):
        raise RuntimeError('Official PDF needs the free Poppler and Italian Tesseract readers')
    remaining=deadline-time.monotonic()
    if remaining<=0:raise RuntimeError('Official PDF OCR time budget exceeded')
    with tempfile.TemporaryDirectory(prefix='official-pdf-') as tmp:
        source=Path(tmp)/'source.pdf';source.write_bytes(pdf);prefix=Path(tmp)/'page'
        subprocess.run(['pdftoppm','-f',str(page),'-singlefile','-r','150','-png',str(source),str(prefix)],
                       check=True,capture_output=True,timeout=min(20,remaining))
        result=subprocess.run(['tesseract','stdin','stdout','-l','ita','--psm','6'],
                              input=prefix.with_suffix('.png').read_bytes(),capture_output=True,
                              # Several OCR workers must not each spawn a team
                              # of OpenMP threads on a small GitHub runner.
                              env={**os.environ,'OMP_THREAD_LIMIT':'1'},
                              check=True,timeout=min(40,max(1,deadline-time.monotonic())))
    return result.stdout.decode('utf-8','strict')


def read_pdf(pdf,ocr=None):
    from pypdf import PdfReader
    if not pdf.startswith(b'%PDF') or len(pdf)>MAX_PDF_BYTES:
        raise RuntimeError('Official attachment is not a bounded PDF')
    reader=PdfReader(io.BytesIO(pdf))
    if reader.is_encrypted or not 1<=len(reader.pages)<=MAX_PAGES:
        raise RuntimeError('Official PDF is encrypted or outside the page bound')
    pages=[page.extract_text() or '' for page in reader.pages]
    bad=[i for i,t in enumerate(pages) if '\ufffd' in t or '\0' in t or len(t.strip())<40]
    if bad:
        deadline=time.monotonic()+180
        engine=ocr or ocr_pdf_page
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            corrected=list(pool.map(lambda i:(i,engine(pdf,i+1,deadline)),bad))
        for i,text in corrected:pages[i]=text
    normalized=[clean_page(text,i+1) for i,text in enumerate(pages)]
    if any(len(text)<40 or '\ufffd' in text or '\0' in text for text in normalized):
        raise RuntimeError('Official PDF has unreadable pages; complete-source review required')
    return '\n'.join(normalized),len(pages),bool(bad)


def read_san_marino(item,fetcher,ocr=None,exclusions=None):
    cached=item.get('text','')
    if (item.get('source_extraction_version')==POLICY and len(cached)>=40
            and hashlib.sha256(cached.encode()).hexdigest()==item.get('source_text_sha256')
            and isinstance(item.get('source_documents'),list)):
        return cached
    url=item['url']
    if not official_article(url):raise RuntimeError('Unverified San Marino article URL')
    resolved,body=fetcher(url,limit=2_000_000,timeout=20)
    if not official_article(resolved) or dict(parse_qsl(urlsplit(resolved).query))!=dict(parse_qsl(urlsplit(url).query)):
        raise RuntimeError('San Marino article redirected to a different source identity')
    parser=ArticleBody();parser.feed(body.decode('utf-8','strict'))
    text=' '.join(parser.parts)
    if not parser.found or len(text)<40:raise RuntimeError('San Marino article has no usable primary body')
    if exclusions is None:
        path=Path(__file__).resolve().parents[1]/'data/government_pdf_exclusions.json'
        exclusions=json.loads(path.read_text()) if path.exists() else {}
    approved_ignored=exclusions.get(url,{})
    docs=[];seen=set();ignored=[];ignored_bytes=0
    for href,label in parser.links:
        target=urljoin(resolved,href);label=' '.join(label.split())
        if re.search(r'\.(?:docx?|odt|rtf)$',urlsplit(target).path,re.I):
            raise RuntimeError('Official non-PDF attachment needs a complete source reader')
        if not urlsplit(target).path.lower().endswith('.pdf'):continue
        identity=official_document(target)
        if not identity:raise RuntimeError('San Marino article links an unapproved PDF origin')
        if not re.search(r'[A-Za-zÀ-ÿ]{3}',label):
            # Do not silently drop an unknown attachment. These exact legacy
            # bytes identify other occasions/speakers, established by source review.
            proof=approved_ignored.get(target)
            if not isinstance(proof,dict) or not proof.get('reason'):
                raise RuntimeError('Unlabelled official PDF requires source identity review')
            final,pdf=fetcher(target,limit=MAX_PDF_BYTES,timeout=25)
            if (official_document(final)!=identity or not pdf.startswith(b'%PDF')
                    or hashlib.sha256(pdf).hexdigest()!=proof.get('pdf_sha256')):
                raise RuntimeError('Reviewed legacy PDF identity changed; no exclusion applied')
            ignored_bytes+=len(pdf)
            if ignored_bytes>MAX_TOTAL_BYTES or len(ignored)>=MAX_DOCUMENTS:
                raise RuntimeError('Legacy PDF identity checks exceed bounds')
            ignored.append({'url':target,'pdf_sha256':proof['pdf_sha256'],'reason':proof['reason']})
            continue
        if identity in seen:continue
        seen.add(identity);docs.append((target,label,identity))
    if len(docs)>MAX_DOCUMENTS:raise RuntimeError('Official PDF attachment count exceeds bound')
    manifest=[];parts=[text];total_bytes=ignored_bytes;total_pages=0
    for target,label,identity in docs:
        final,pdf=fetcher(target,limit=MAX_PDF_BYTES,timeout=25)
        if official_document(final)!=identity:raise RuntimeError('Official PDF redirected to another document')
        total_bytes+=len(pdf)
        if total_bytes>MAX_TOTAL_BYTES:raise RuntimeError('Official PDF attachments exceed total byte bound')
        extracted,pages,used_ocr=read_pdf(pdf,ocr=ocr);total_pages+=pages
        if total_pages>MAX_TOTAL_PAGES:raise RuntimeError('Official PDF attachments exceed total page bound')
        parts.append(label+'\n'+extracted)
        manifest.append({'url':target,'label':label,'pdf_sha256':hashlib.sha256(pdf).hexdigest(),
                         'pages':pages,'used_free_ocr':used_ocr})
    complete='\n\n'.join(parts)
    if len(complete)>MAX_SOURCE_CHARS:raise RuntimeError('Complete official source exceeds the existing reading bound')
    item.update(text=complete,source_extraction_version=POLICY,source_documents=manifest,
                source_ignored_documents=ignored,
                source_text_sha256=hashlib.sha256(complete.encode()).hexdigest())
    return complete


def stage_approved_repairs(items,repairs,reader):
    """One new full-source input, never a replay of a failed or reviewed input."""
    from government_reviews import source_evidence_fingerprint,PRIVATE_CHECKPOINT_FIELDS
    changed=[]
    for repair in repairs:
        item=items.get(repair['id'])
        # Isolated checkpoints and a new installation need not contain this
        # historical record. New discovery uses the same complete-source reader.
        if not item:continue
        saved=[{'url':d['url'],'pdf_sha256':d['pdf_sha256']} for d in item.get('source_documents',[])]
        if item.get('source_extraction_version')==POLICY and saved==repair['documents']:continue
        if item.get('human_reviewed') or item.get('source_reviewed'):
            raise RuntimeError('Reviewed official document requires owner/source review before replacement')
        if (item.get('classification_status')!='provisional'
                or source_evidence_fingerprint(item)!=repair['source_evidence_fingerprint']
                or item.get('url')!=repair['source_url']
                or item.get('source_revision_pending') or item.get('source_revision_sha256')
                or item.get('classification_error') or item.get('withhold_reason')
                or item.get('classification_failure_history')
                or any(item.get(k) for k in PRIVATE_CHECKPOINT_FIELDS)):
            raise RuntimeError('Approved document repair input or private hold changed; no retry')
        staged=dict(item);text=reader(staged)
        actual=[{'url':d['url'],'pdf_sha256':d['pdf_sha256']} for d in staged.get('source_documents',[])]
        if actual!=repair['documents']:raise RuntimeError('Reviewed official document bytes changed')
        staged.update(classification_status='pending_classification',source_revision_pending=True,
                      source_revision_sha256=staged['source_text_sha256'],source_text_chars=len(text),
                      ai_announcement={'status':'unverified','reason':'source_revision_pending'})
        staged.pop('ai_announcement_review_version',None)
        item.clear();item.update(staged);changed.append(item['id'])
    return changed
