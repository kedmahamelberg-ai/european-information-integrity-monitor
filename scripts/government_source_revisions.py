"""Bounded normal-collection checks for same-URL Belarus source revisions."""
import copy
import datetime as dt
import hashlib
import json
import time
import urllib.parse


def held(item):
    attempt=item.get('ai_announcement_attempt') or {}
    decision=item.get('ai_announcement') or {}
    return bool(item.get('classification_error') or item.get('classification_diagnostics')
        or item.get('source_revision_pending')
        or attempt.get('status') in {'started','failed'}
        or (decision.get('status')=='unverified' and decision.get('reason') not in
            {'classification_incomplete','source_revision_pending'}))


def staged_native(item):
    checkpoint=item.get('translation_checkpoint') or {}
    key=checkpoint.get('source_revision_current')
    proof=(checkpoint.get('source_revision_history') or {}).get(key) or {}
    if not item.get('source_revision_pending') or not key:
        return None
    if item.get('human_reviewed') or item.get('source_reviewed'):
        return None
    native=proof.get('native_source','')
    if (not (item.get('country_code')=='BY' or (item.get('country_code')=='SE' and proof.get('review_sha256'))) or proof.get('source_url')!=item.get('url')
            or key!=item.get('source_revision_sha256')
            or not native or hashlib.sha256(native.encode()).hexdigest()!=key
            or item.get('text')!=native):
        raise RuntimeError('Pinned source revision identity or native input changed')
    return native


def probe_recent_belarus(items,metadata,end,read_source,*,max_items=20,seconds=90):
    """New full inputs may queue; failed inputs and signed fields never requeue."""
    lower=end-dt.timedelta(days=2)
    rows=[]
    for item in items:
        url=urllib.parse.urlsplit(item.get('url',''))
        try:published=dt.datetime.fromisoformat(item.get('published_at','').replace('Z','+00:00'))
        except (ValueError,TypeError):continue
        if (item.get('country_code')=='BY' and url.scheme=='https'
                and url.netloc=='president.gov.by' and url.path.startswith('/ru/events/')
                and published.tzinfo and lower<=published<=end
                and item.get('classification_status') in {'provisional','human_reviewed'}
                and not held(item)):
            rows.append(item)
    prior=metadata.get('recent_revision_checks') or {}
    checks={item['id']:copy.deepcopy(prior[item['id']]) for item in rows if item['id'] in prior}
    rows.sort(key=lambda item:(checks.get(item['id'],{}).get('checked_at',''),item['published_at'],item['id']))
    report={'checked_ids':[],'staged_ids':[],'protected_changed_ids':[],'errors':[],
            'deferred_ids':[],'model_requests':0}
    deadline=time.monotonic()+seconds
    for index,item in enumerate(rows):
        if index>=max_items or time.monotonic()>=deadline:
            report['deferred_ids']=[row['id'] for row in rows[index:]];break
        ident=item['id']
        try:
            native=read_source(copy.deepcopy(item))
            if not isinstance(native,str) or not 40<=len(native)<=120_000:
                raise RuntimeError('Revised official source is missing or exceeds the reader limit')
        except Exception as error:
            report['errors'].append({'id':ident,'error':type(error).__name__})
            checks[ident]={**checks.get(ident,{}),'checked_at':dt.datetime.now(dt.timezone.utc).isoformat(),
                           'status':'source_unverified'}
            continue
        sha=hashlib.sha256(native.encode()).hexdigest();old=checks.get(ident,{})
        baseline=item.get('source_text_sha256') or old.get('source_sha256')
        # Old checkpoints discarded native bodies. A large growth proves a
        # notice expansion; smaller changes establish a baseline, not a QA pass.
        old_chars=item.get('source_text_chars')
        expanded=(isinstance(old_chars,int) and len(native)-old_chars>=max(200,old_chars//5))
        changed=(baseline!=sha if baseline else expanded)
        observed=dt.datetime.now(dt.timezone.utc).isoformat()
        checks[ident]={'checked_at':observed,'source_sha256':sha,'source_chars':len(native),'status':'observed'}
        report['checked_ids'].append(ident)
        if not changed:continue
        before={key:copy.deepcopy(value) for key,value in item.items() if key!='translation_checkpoint'}
        checkpoint=copy.deepcopy(item.get('translation_checkpoint') or {})
        old_checkpoint_sha=hashlib.sha256(json.dumps(checkpoint,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        history=checkpoint.setdefault('source_revision_history',{})
        if sha in history:
            # Existing evidence is not permission to replay an earlier input.
            item['source_revision_pending']=True;item['source_revision_sha256']=sha
            report['protected_changed_ids'].append(ident)
            report['errors'].append({'id':ident,'error':'source_revision_already_retained'});continue
        history[sha]={'source_url':item['url'],'native_source':native,'observed_at':observed,
            'previous_item':before,'previous_checkpoint_sha256':old_checkpoint_sha}
        checkpoint['source_revision_current']=sha
        item['translation_checkpoint']=checkpoint
        item['source_revision_pending']=True;item['source_revision_sha256']=sha
        if item.get('human_reviewed') or item.get('source_reviewed'):
            report['protected_changed_ids'].append(ident)
            continue
        item.update(text=native,source_text_sha256=sha,source_text_chars=len(native),
                    classification_status='pending_classification',
                    ai_announcement={'status':'unverified','reason':'source_revision_pending'})
        item.pop('ai_announcement_review_version',None)
        report['staged_ids'].append(ident)
    metadata['recent_revision_checks']=checks
    metadata['recent_revision_report']={'observed_at':dt.datetime.now(dt.timezone.utc).isoformat(),
                                        'collection_cutoff':end.isoformat(),**report}
    return report
