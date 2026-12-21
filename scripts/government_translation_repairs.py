"""Apply an inspected replacement chunk without repeating its rejected request."""
import copy
import hashlib
import json
import os


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
                                    separators=(',',':')).encode()).hexdigest()


def stage_reviewed_rejected_translations(items, reviews):
    """Reuse a fully read rejected translation after repairing only its bad summary."""
    from collect_government_news import translation_chunks
    from government_reviews import source_evidence_fingerprint
    from government_copy_contract import unsupported_copy_artifacts, copy_fact_issues
    changed=[]
    for review in reviews:
        item=items.get(review['id'])
        if not item:
            continue
        checkpoint=item.get('translation_checkpoint') or {}
        review_sha=digest(review)
        previous=checkpoint.get('source_bound_rejected_translation_previous') or {}
        if previous.get('review_sha256')==review_sha:
            continue
        source=item.get('text') or ''
        if review.get('review_kind')=='split_sentence':
            if stage_reviewed_join(item,review):
                changed.append(item['id'])
            continue
        diagnostics=item.get('classification_diagnostics') or {}
        rejected=diagnostics.get('rejected_output') or {}
        source_sha=hashlib.sha256(source.encode()).hexdigest()
        chunks=translation_chunks(source,sentence_boundaries=True)
        first_chunk=chunks[0] if chunks else ''
        first_sha=hashlib.sha256(first_chunk.encode()).hexdigest()
        key=hashlib.sha256((review.get('model','')+'\ntranslation-v2\n'+first_chunk).encode()).hexdigest()
        result={'english_translation':review.get('reviewed_translation'),
                'short_english_summary':review.get('reviewed_summary')}
        valid=(review.get('review_origin')=='source_reviewed_agent'
               and item.get('country_code')=='HR'
               and item.get('url')==review.get('source_url')
               and item.get('title')==review.get('source_title')
               and item.get('classification_status')=='needs_review'
               and item.get('classification_error')==review.get('classification_error')=='unsupported_generated_copy_artifact'
               and not item.get('human_reviewed') and not item.get('source_reviewed')
               and not item.get('model_recovery_version')
               and not item.get('classification_failure_history')
               and not item.get('withhold_reason')
               and not item.get('english_translation')
               and diagnostics.get('stage')=='translation'
               and not diagnostics.get('policy_denial')
               and source_sha==review.get('source_text_sha256')
               and source==review.get('reviewed_native_source')
               and diagnostics.get('source_sha256')==first_sha==review.get('source_chunk_sha256',first_sha)
               and diagnostics.get('source_text')==first_chunk==review.get('reviewed_native_chunk',source)
               and len(first_chunk)==review.get('source_chunk_chars',len(source))
               and diagnostics.get('request_sha256')==review.get('request_sha256')
               and diagnostics.get('response_id')==review.get('response_id')
               and digest(diagnostics)==review.get('diagnostics_sha256')
               and digest(rejected)==review.get('rejected_output_sha256')
               and rejected.get('english_translation')==result['english_translation']
               and source_evidence_fingerprint(item)==review.get('source_evidence_fingerprint')
               and len(source)==review.get('source_text_chars')
               and 300<=len(source)<=75_000
               and review.get('model')==os.getenv('GOVERNMENT_MODEL','gpt-6-luna')
               and digest(checkpoint)==review.get('checkpoint_before_sha256')
               and key==review.get('checkpoint_key') and key not in checkpoint
               and (len(chunks)==1 or checkpoint.get('translation-plan-sentence-v1:'+source_sha)=={'boundary_policy':'sentence-v1'})
               and isinstance(result['english_translation'],str)
               and 300<=len(result['english_translation'])<=75_000
               and isinstance(result['short_english_summary'],str)
               and 1<=len(result['short_english_summary'].split())<=45)
        if not valid or unsupported_copy_artifacts(source,result) or copy_fact_issues(source,result):
            print('::warning::Reviewed rejected translation input changed or failed copy checks: '
                  +str(review.get('id')),flush=True)
            continue
        staged=copy.deepcopy(item)
        cp=staged.setdefault('translation_checkpoint',{})
        cp['source_bound_rejected_translation_previous']={
            'review_sha256':review_sha,'source_sha256':source_sha,
            'classification_error':item['classification_error'],
            'original_checkpoint':copy.deepcopy(checkpoint),
            'original_diagnostics':copy.deepcopy(diagnostics)}
        cp[key]=copy.deepcopy(result)
        staged['classification_status']='pending_classification'
        item.clear();item.update(staged);changed.append(item['id'])
    return changed


def stage_reviewed_chunks(items,repairs):
    from collect_government_news import translation_chunks
    from government_reviews import source_evidence_fingerprint
    from government_copy_contract import unsupported_copy_artifacts,copy_fact_issues
    changed=[]
    for repair in repairs:
        item=items.get(repair['id'])
        if not item:continue
        checkpoint=item.get('translation_checkpoint') or {}
        reviewed=digest(repair)
        prior=checkpoint.get('source_bound_chunk_repair_previous') or {}
        if prior.get('review_sha256')==reviewed:
            # A later failure or success is not a reason to run this repair again.
            continue
        source=repair['native_source'];source_sha=hashlib.sha256(source.encode()).hexdigest()
        docs=[{'url':d.get('url'),'pdf_sha256':d.get('pdf_sha256')} for d in item.get('source_documents',[])]
        if (repair.get('review_origin')!='source_reviewed_agent'
                or item.get('human_reviewed') or item.get('source_reviewed')
                or item.get('url')!=repair['source_url']
                or item.get('classification_status')!='needs_review'
                or item.get('classification_error')!='unsupported_generated_copy_artifact'
                or item.get('classification_diagnostics') or item.get('model_recovery_version')
                or item.get('classification_failure_history') or item.get('withhold_reason')
                or item.get('english_translation')
                or (item.get('text') and hashlib.sha256(item['text'].encode()).hexdigest()!=source_sha)
                or source_evidence_fingerprint(item)!=repair['source_evidence_fingerprint']
                or os.getenv('GOVERNMENT_MODEL','gpt-6-luna')!=repair['model']
                or not item.get('source_revision_pending')
                or item.get('source_text_sha256')!=source_sha
                or item.get('source_revision_sha256')!=source_sha
                or item.get('source_text_chars')!=len(source)
                or source_sha!=repair['source_text_sha256']
                or docs!=repair['documents'] or not 300<=len(source)<=75_000
                or item.get('ai_announcement_attempt')
                or digest(checkpoint)!=repair['checkpoint_before_sha256']):
            raise RuntimeError('Reviewed translation repair input changed; no retry or hold reset')
        plan='translation-plan-sentence-v1:'+source_sha
        if checkpoint.get(plan)!={'boundary_policy':'sentence-v1'}:
            raise RuntimeError('Reviewed translation boundary plan changed')
        chunks=translation_chunks(source,sentence_boundaries=True)
        chunk=chunks[repair['chunk_number']-1]
        key=hashlib.sha256(('gpt-6-luna\ntranslation-v2\n'+chunk).encode()).hexdigest()
        result=repair['reviewed_translation']
        if (key!=repair['checkpoint_key'] or key in checkpoint
                or hashlib.sha256(chunk.encode()).hexdigest()!=repair['chunk_source_sha256']
                or set(result)!={'english_translation','short_english_summary'}
                or not isinstance(result['english_translation'],str)
                or not 100<=len(result['english_translation'])<=15_000
                or not isinstance(result['short_english_summary'],str)
                or not 1<=len(result['short_english_summary'].split())<=45
                or unsupported_copy_artifacts(chunk,result) or copy_fact_issues(chunk,result)):
            raise RuntimeError('Reviewed translation replacement failed exact source/copy checks')
        staged=copy.deepcopy(item);cp=staged['translation_checkpoint']
        cp['source_bound_chunk_repair_previous']={
            'review_sha256':reviewed,'source_sha256':source_sha,'checkpoint_key':key,
            'classification_error':item['classification_error'],
            'rejected_output_retained':False,
            'original_checkpoint':copy.deepcopy(checkpoint)}
        cp[key]=copy.deepcopy(result)
        staged.update(text=source,translation_complete=False,classification_status='pending_classification')
        # Preserve the old error until normal processing starts. The review
        # replaces exactly one rejected chunk; it does not judge any label.
        item.clear();item.update(staged);changed.append(item['id'])
    return changed


def stage_reviewed_join(item, review):
    """Repair one fully reviewed legacy join without requesting either chunk again."""
    from collect_government_news import translation_chunks
    from government_reviews import source_evidence_fingerprint
    from government_copy_contract import invented_translation_notice, copy_fact_issues, unsupported_copy_artifacts
    source=item.get('text') or ''
    cp=item.get('translation_checkpoint') or {}
    model=os.getenv('GOVERNMENT_MODEL','gpt-6-luna')
    if (item['id']!=review['id'] or item.get('url')!=review['source_url']
            or review.get('review_origin')!='source_reviewed_agent'
            or item.get('classification_status')!='needs_review'
            or item.get('classification_error')!='combined_translation_contains_invented_truncation_notice'
            or any(item.get(k) for k in ('human_reviewed','source_reviewed','withhold_reason',
                'classification_diagnostics','classification_failure_history','model_recovery_version',
                'english_translation','ai_announcement_attempt','source_revision_pending'))
            or model!=review['model'] or digest(cp)!=review['checkpoint_sha256']
            or source_evidence_fingerprint(item)!=review['source_evidence_fingerprint']
            or hashlib.sha256(source.encode()).hexdigest()!=review['source_sha256']):
        return False
    chunks=translation_chunks(source)
    keys=[hashlib.sha256((model+'\ntranslation-v2\n'+c).encode()).hexdigest() for c in chunks]
    if len(keys)!=2 or set(cp)!=set(keys):
        return False
    left,right=[cp[k]['english_translation'] for k in keys]
    end,start=review['left_tail'],review['right_start']
    if not (end and start and left.endswith(end) and right.startswith(start)
            and invented_translation_notice(source,left+'\n'+right)):
        return False
    fixed=copy.deepcopy(cp)
    fixed[keys[0]]['english_translation']=left[:-len(end)]+review['replacement']
    fixed[keys[1]]['english_translation']=right[len(start):].strip()
    combined='\n'.join(fixed[k]['english_translation'] for k in keys)
    result={'english_translation':combined,'short_english_summary':review['summary']}
    if (not 1<=len(review['summary'].split())<=45 or invented_translation_notice(source,combined)
            or unsupported_copy_artifacts(source,result) or copy_fact_issues(source,result)
            or any(copy_fact_issues(c,fixed[k]) for c,k in zip(chunks,keys))):
        return False
    summaries='\n'.join(cp[k]['short_english_summary'].strip() for k in keys)
    key=hashlib.sha256((model+'\nsummary-v1\n'+summaries).encode()).hexdigest()
    fixed[key]={'short_english_summary':review['summary']}
    fixed['source_bound_rejected_translation_previous']={
        'review_sha256':digest(review),'source_sha256':review['source_sha256'],
        'classification_error':item['classification_error'],'original_checkpoint':cp}
    item.update(translation_checkpoint=fixed,classification_status='pending_classification')
    return True
