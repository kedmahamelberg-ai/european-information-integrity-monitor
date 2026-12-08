"""Apply an inspected replacement chunk without repeating its rejected request."""
import copy
import hashlib
import json
import os


def digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,
                                    separators=(',',':')).encode()).hexdigest()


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
