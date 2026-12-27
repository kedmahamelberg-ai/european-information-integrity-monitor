"""Resume an owner-requested historical comparison inside the existing audit job.

One worker, one saved checkpoint, bounded requests and no automatic corrections.
The report deliberately separates comparison coverage from resolved review.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

import audit_government_sources as audit

PROFILE = Path('config/government_source_audit_backfill.json')


def policy_hash():
    return hashlib.sha256((audit.TOPIC_GUIDANCE + audit.AI_COPY_GUIDANCE +
                           audit.COPY_FACT_GUIDANCE).encode()).hexdigest()


def ids_hash(ids):
    return hashlib.sha256(('\n'.join(sorted(ids)) + '\n').encode()).hexdigest()


def pin_cohort(profile, state, items):
    cohorts = state.setdefault('backfill_cohorts', {})
    if profile['cohort'] not in cohorts:
        ids = sorted(item['id'] for item in items)
        if len(set(ids)) != profile['initial_item_count'] or ids_hash(ids) != profile['initial_ids_sha256']:
            raise RuntimeError('Historical cohort changed before it was pinned; source review is required')
        cohorts[profile['cohort']] = {'ids': ids, 'ids_sha256': ids_hash(ids),
            'policy_sha256': profile['policy_sha256'],
            'pinned_at': dt.datetime.now(dt.timezone.utc).isoformat()}
    cohort = cohorts[profile['cohort']]
    if (profile['policy_sha256'] != policy_hash() or
            cohort['policy_sha256'] != profile['policy_sha256']):
        raise RuntimeError('Historical audit policy changed; do not silently restart the cohort')
    return cohort


def reconciled_duplicates(absent, items, compared, state):
    """Explain retired IDs without inventing comparisons or changing the pinned set."""
    checked = state.get('checked', {})
    findings = state.get('findings', {})
    by_url = {}
    for item in items:
        by_url.setdefault(item.get('url'), []).append(item['id'])
    resolved = {}
    for old in absent:
        previous = checked.get(old, {})
        url = previous.get('source_url')
        if not url or len(by_url.get(url, [])) != 1 or old in findings:
            continue
        survivor = by_url[url][0]
        current = checked.get(survivor, {})
        if (survivor in compared and survivor not in findings
                and previous.get('issue_count') == current.get('issue_count') == 0
                and current.get('source_url') == url
                and previous.get('fingerprint')
                and previous['fingerprint'] == current.get('fingerprint')):
            resolved[old] = survivor
    return resolved


def progress(cohort, items, state):
    by_id = {item['id']:item for item in items}
    members = [by_id[ident] for ident in cohort['ids'] if ident in by_id]
    checked = state.get('checked', {})
    compared = {item['id'] for item in members
                if checked.get(item['id'], {}).get('fingerprint') == audit.audit_fingerprint(item)}
    unresolved = sorted(set(cohort['ids']) & set(state.get('findings', {})))
    unclassified = sorted(item['id'] for item in members if
                          item.get('classification_status') in {'needs_review','pending_classification','source_incomplete'})
    absent = sorted(set(cohort['ids']) - set(by_id))
    duplicates = reconciled_duplicates(absent, items, compared, state)
    missing = sorted(set(absent) - set(duplicates))
    remaining = sorted(set(cohort['ids']) - compared - set(duplicates))
    blockers = {}
    for ident in remaining:
        item = by_id.get(ident)
        finding = state.get('findings', {}).get(ident, {})
        previous = state.get('attempted', {}).get(ident, {})
        if not item:
            reason = 'missing'
        elif item.get('classification_status') in ('pending_classification', 'source_incomplete'):
            reason = item['classification_status']
        elif audit.held_model_input(item, previous, finding):
            reason = 'input_or_evaluation_hold'
        elif finding.get('status') == 'source_unverified':
            reason = 'source_unverified'
        else:
            reason = 'pending_comparison'
        blockers.setdefault(reason, []).append(ident)
    return {'cohort_total': len(cohort['ids']), 'current_comparisons': len(compared),
        'reconciled_duplicate_ids': duplicates, 'absent_ids': absent,
        'comparison_blockers': blockers,
        'remaining_comparison_ids': remaining, 'unresolved_finding_ids': unresolved,
        'unclassified_ids': unclassified, 'missing_ids': missing,
        'comparison_complete': not remaining and not missing,
        'review_complete': not (remaining or missing or unresolved or unclassified),
        'human_approval_implied': False}


def run_batch(limit, cohort_path=None):
    args = ['audit_government_sources.py', '--limit', str(limit)]
    if cohort_path: args += ['--cohort-state', str(cohort_path)]
    previous = sys.argv
    try:
        sys.argv = args
        audit.main()
    finally:
        sys.argv = previous
    return json.loads(audit.REPORT.read_text()).get('newly_attempted_ids', [])


def load_state():
    return json.loads(audit.STATE.read_text()) if audit.STATE.exists() else {
        'version':1, 'checked':{}, 'findings':{}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit',type=int,default=15)
    parser.add_argument('--plan',action='store_true')
    args = parser.parse_args()
    if not 1 <= args.limit <= 30: parser.error('Routine limit must be1..30')
    profile = json.loads(PROFILE.read_text()) if PROFILE.exists() else {}
    if not profile.get('enabled'):
        if args.plan:
            previous=sys.argv
            try: sys.argv=['audit_government_sources.py','--limit',str(args.limit),'--plan'];audit.main()
            finally: sys.argv=previous
        else: run_batch(args.limit)
        return
    maximum = profile['max_items_per_run']; seconds = profile['time_budget_seconds']; reserve = profile['reserve_seconds']
    if not args.limit <= maximum <= 300 or not 300 <= seconds <= 1800 or not 120 <= reserve < seconds:
        raise RuntimeError('Historical audit limits are outside their reviewed bounds')
    snapshot = audit.fetch_snapshot(); state = load_state()
    cohort = pin_cohort(profile,state,snapshot['items'])
    pending = audit.select_batch(snapshot['items'],state['checked'],state.get('attempted',{}),
        maximum,dt.datetime.now(dt.timezone.utc),state.get('seen_ids'),state.get('findings'))
    # The first routine batch still prioritises fresh publications. Plan the
    # historical route conservatively so later Malta IDs do not lose access.
    needs_malta = any(item['country_code']=='MT' for item in snapshot['items']
                      if item['id'] in set(cohort['ids'])) or any(item['country_code']=='MT' for item in pending[:args.limit])
    if args.plan:
        if os.environ.get('GITHUB_OUTPUT'):
            with open(os.environ['GITHUB_OUTPUT'],'a') as out:out.write('needs_malta='+str(needs_malta).lower()+'\n')
        print(json.dumps({'cohort':profile['cohort'],'cohort_total':len(cohort['ids']),
            'routine_limit':args.limit,'maximum_total_comparisons':maximum,'time_budget_seconds':seconds,
            'needs_malta':needs_malta,'model_calls':0}))
        return
    audit.STATE.parent.mkdir(parents=True,exist_ok=True)
    audit.STATE.write_text(json.dumps(state,ensure_ascii=False,indent=2)+'\n')
    stop = dt.datetime.now(dt.timezone.utc)+dt.timedelta(seconds=seconds-reserve)
    previous_deadline = os.environ.get('GOVERNMENT_AUDIT_STOP_STARTING_AT')
    os.environ['GOVERNMENT_AUDIT_STOP_STARTING_AT']=stop.isoformat()
    processed=[]
    try:
        processed.extend(run_batch(args.limit))
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'cohort.json'
            while len(processed)<maximum and dt.datetime.now(dt.timezone.utc)<stop:
                path.write_text(json.dumps({**cohort,'exclude_ids':processed}))
                batch=run_batch(min(30,maximum-len(processed)),path)
                if not batch:break
                if set(batch)&set(processed):raise RuntimeError('Audit repeated an ID in the same run')
                processed.extend(batch)
    finally:
        if previous_deadline is None:os.environ.pop('GOVERNMENT_AUDIT_STOP_STARTING_AT',None)
        else:os.environ['GOVERNMENT_AUDIT_STOP_STARTING_AT']=previous_deadline
    state=load_state();current=audit.fetch_snapshot()
    result=progress(cohort,current['items'],state)
    report=json.loads(audit.REPORT.read_text())
    report.update(newly_attempted_ids=processed,historical_backfill=result,
        run_limits={'maximum_total_comparisons':maximum,'time_budget_seconds':seconds})
    audit.REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps({'attempted_this_run':len(processed),
        'reconciled_duplicates':len(result['reconciled_duplicate_ids']),
        'comparison_blockers':{k:len(v) for k,v in result['comparison_blockers'].items()},'cohort_total':result['cohort_total'],
        'current_comparisons':result['current_comparisons'],'comparison_complete':result['comparison_complete'],
        'unresolved_findings':len(result['unresolved_finding_ids']),'review_complete':result['review_complete']}))


if __name__=='__main__':main()
