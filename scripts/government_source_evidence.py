"""Bounded private originals for reviewed official runner source readers.

Source capture never calls a model, rewrites a record, or resets an audit pin.
It also retains the already-fetched originals during ordinary scheduled audits.
"""
import argparse
import copy
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import urlsplit
from government_reviews import source_evidence_fingerprint

MAX_RECORDS = 3
MAX_SOURCE_CHARS = 120_000
MAX_FILE_BYTES = 2_000_000
IDENT = re.compile(r'[a-f0-9]{20}')
MALTA_PATH = re.compile(r'/press-release/\d{4}/pr\d{6}(?:en)?(?:-\d+)?/?')


def allowed_item(item):
    url = urlsplit(str(item.get('url', '')))
    if item.get('country_code')=='SM':
        # One source-reviewed speech input needs a zero-model runner capture
        # after a failed translation discarded its platform-specific OCR text.
        # This is not permission to fetch arbitrary URLs or release a model hold.
        from government_pdf_sources import POLICY,official_article
        repairs=json.loads((Path(__file__).resolve().parents[1]/'data/government_document_repairs.json').read_text())
        proof=next((x for x in repairs if x['id']==item.get('id') and x['source_url']==item.get('url')),None)
        documents=[{'url':x.get('url'),'pdf_sha256':x.get('pdf_sha256')} for x in item.get('source_documents',[])]
        return bool(proof and official_article(item['url'])
                    and item.get('source_extraction_version')==POLICY
                    and documents==proof['documents'])
    return (item.get('country_code') == 'MT' and IDENT.fullmatch(str(item.get('id', '')))
            and url.scheme == 'https' and url.netloc == 'departmentofinformation.gov.mt'
            and not url.query and not url.fragment and MALTA_PATH.fullmatch(url.path))


def build_plan(snapshot, ids):
    values = ids.split(',') if isinstance(ids, str) else list(ids)
    if not 1 <= len(values) <= MAX_RECORDS or len(set(values)) != len(values):
        raise ValueError('Capture requires 1..3 unique exact saved IDs')
    if any(not IDENT.fullmatch(value) for value in values):
        raise ValueError('Invalid source capture ID')
    items = snapshot.get('items') or []
    selected = []
    for ident in values:
        matches = [item for item in items if item.get('id') == ident]
        if len(matches) != 1 or not allowed_item(matches[0]):
            raise ValueError('Capture ID is not a unique approved official source record: ' + ident)
        selected.append(copy.deepcopy(matches[0]))
    return {'version': 1, 'source_only': True, 'model_calls': 0,
            'snapshot_as_of': snapshot.get('as_of'), 'items': selected}


def retain_source_evidence(item, source, retrieved=None, *, output=None):
    target = output or os.environ.get('GOVERNMENT_AUDIT_SOURCE_EVIDENCE')
    if not target or not allowed_item(item):
        return False
    if not isinstance(source, str) or not 40 <= len(source) <= MAX_SOURCE_CHARS:
        raise ValueError('Capture requires a complete bounded source; never truncate it')
    path = Path(target)
    report = json.loads(path.read_text()) if path.exists() else {
        'version': 1, 'source_only_evidence': True, 'model_calls_for_capture': 0, 'records': {}}
    records = report['records']
    if item['id'] not in records and len(records) >= MAX_RECORDS:
        return False
    metadata = retrieved or item
    records[item['id']] = {
        'captured_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'source_url': item['url'], 'source_evidence_fingerprint': source_evidence_fingerprint(item),
        'saved_record': copy.deepcopy(item),
        'retrieved_identity': {key:metadata[key] for key in (
            'url', 'title', 'published_at', 'published_date', 'full_source_url',
            'source_extraction_version','source_documents','source_ignored_documents') if key in metadata},
        'source_text': source, 'source_text_chars': len(source),
        'source_text_sha256': hashlib.sha256(source.encode()).hexdigest(),
        'complete_reader_result': True, 'source_audit_pass_claimed': False}
    payload = (json.dumps(report, ensure_ascii=False, indent=2) + '\n').encode()
    if len(payload) > MAX_FILE_BYTES:
        raise ValueError('Source evidence exceeds its bounded artifact limit')
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + '.tmp')
    temporary.write_bytes(payload)
    temporary.replace(path)
    return True


def main(argv=None, *, snapshot_loader=None, reader=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--ids', default='')
    parser.add_argument('--request-file', type=Path)
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--plan-file', type=Path, default=Path('government-source-capture-plan.json'))
    parser.add_argument('--output', type=Path, default=Path('government-source-evidence.json'))
    args = parser.parse_args(argv)
    ids = args.ids
    if not ids:
        if args.request_file is None:
            parser.error('--ids or --request-file is required')
        request = json.loads(args.request_file.read_text())
        if request.get('version') != 1 or request.get('source_only') is not True:
            raise ValueError('Expected an explicit source-only evidence request')
        ids = request['ids']
    if args.plan:
        if snapshot_loader is None:
            from audit_government_sources import fetch_snapshot
            snapshot_loader = fetch_snapshot
        plan = build_plan(snapshot_loader(), ids)
        args.plan_file.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + '\n')
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'], 'a') as stream:
                stream.write('needs_malta='+str(any(x.get('country_code')=='MT' for x in plan['items'])).lower()+'\n')
        print(json.dumps({'planned_ids': [item['id'] for item in plan['items']], 'model_calls': 0}))
        return 0
    plan = json.loads(args.plan_file.read_text())
    # Validate the persisted plan again. Input text is never interpreted as a URL or command.
    checked = build_plan({'items': plan['items'], 'as_of': plan.get('snapshot_as_of')}, ids)
    if reader is None:
        from collect_government_news import article_text
        reader = article_text
    failures = []
    for item in checked['items']:
        try:
            retrieved = copy.deepcopy(item)
            source = reader(retrieved)
            if (item.get('country_code')=='SM'
                    and hashlib.sha256(source.encode()).hexdigest()!=item.get('source_text_sha256')):
                raise ValueError('Runner complete source differs from the held input; no recovery or reseeding allowed')
            if not retain_source_evidence(item, source, retrieved, output=args.output):
                raise ValueError('Source evidence cap reached')
        except Exception as error:
            failures.append({'id': item['id'], 'source_url': item['url'],
                             'error': str(error)[:500], 'source_audit_pass_claimed': False})
    if failures:
        report = json.loads(args.output.read_text()) if args.output.exists() else {
            'version': 1, 'source_only_evidence': True, 'model_calls_for_capture': 0, 'records': {}}
        report['source_access_failures'] = failures
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(json.dumps({'captured': len(checked['items']) - len(failures),
                      'source_access_failures': len(failures), 'model_calls': 0}))
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
