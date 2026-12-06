"""Keep successful source checks distinct from a later site publication."""
from datetime import datetime
from zoneinfo import ZoneInfo


def fresh_pending(item):
    """A cleared error is not proof that a previously failed model seed is new."""
    return (item.get('classification_status') == 'pending_classification'
            and not any(item.get(key) for key in (
                'classification_error', 'model_recovery_version',
                'classification_failure_history', 'withhold_reason',
                'human_reviewed', 'source_reviewed')))


def preserve_model_holds(items):
    """Quarantine legacy version-only recoveries; never reset accepted reviews."""
    for item in items:
        if (item.get('classification_status') == 'pending_classification'
                and item.get('model_recovery_version')
                and not item.get('human_reviewed') and not item.get('source_reviewed')):
            item['classification_status'] = 'needs_review'
            item.setdefault('classification_error', 'legacy_recovery_requires_source_review')


def retain_native_publication_day(item, timezones):
    """Retain the publisher's day, never substitute an event or update date."""
    if (item.get('human_reviewed') or item.get('published_date')
            or not (zone := timezones.get(item.get('country_code')))):
        return
    try:
        instant = datetime.fromisoformat(item['published_at'].replace('Z', '+00:00'))
        if instant.tzinfo is None:
            return
        item['published_date'] = instant.astimezone(ZoneInfo(str(zone))).date().isoformat()
    except (KeyError, TypeError, ValueError):
        return


def stamp_collection_cutoffs(snapshot, source_cursors):
    cursors = dict(snapshot.get("source_collection_cutoffs") or {})
    # Legacy public snapshots retain the collection window and successful
    # discovery statuses, even when a later repair changed their as_of time.
    candidates = [(row.get("country_code"), snapshot.get("window_end"))
                  for row in snapshot.get("sources", [])
                  if row.get("status") == "discovered" and row.get("country_code")]
    candidates += list((source_cursors or {}).items())
    for code, value in candidates:
        try:
            instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
            previous = datetime.fromisoformat(cursors[code].replace("Z", "+00:00")) if code in cursors else None
            if instant.tzinfo is None or (previous and previous.tzinfo is None):
                continue
            if previous is None or instant > previous:
                cursors[code] = value
        except (ValueError, AttributeError, TypeError):
            continue
    if cursors:
        snapshot["source_collection_cutoffs"] = cursors
        snapshot["latest_source_collection_cutoff"] = max(
            cursors.values(), key=lambda value: datetime.fromisoformat(value.replace("Z", "+00:00")))
    return snapshot


def choose_public_government_snapshot(saved, published):
    """Compare content cutoffs before a later repair's publication timestamp."""
    if saved is None or len(published["items"]) > len(saved["items"]):
        return published
    if len(published["items"]) < len(saved["items"]):
        return saved
    def instant(value):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return parsed if parsed.tzinfo else None
        except (AttributeError, TypeError, ValueError):
            return None
    live_cutoff = instant(published.get("window_end")) or instant(published.get("as_of"))
    saved_cutoff = instant(saved.get("window_end")) or instant(saved.get("as_of"))
    if live_cutoff and saved_cutoff and live_cutoff != saved_cutoff:
        return published if live_cutoff > saved_cutoff else saved
    live_at, saved_at = instant(published.get("as_of")), instant(saved.get("as_of"))
    return published if live_at and (not saved_at or live_at >= saved_at) else saved


def publication_checkpoint_run(cache_key, repository, api):
    """Select only a main collector checkpoint whose source work and build passed."""
    import re
    match = re.fullmatch(r"government-checkpoint-hybrid-v3-main-(\d+)", cache_key or "")
    if not match:
        raise ValueError("Government publication requires a main checkpoint cache key")
    run_id = int(match.group(1))
    run = api(f"repos/{repository}/actions/runs/{run_id}")
    if (run.get('head_branch') != 'main'
            or run.get('repository', {}).get('full_name') != repository
            or run.get('head_repository', {}).get('full_name') != repository
            or run.get('path') != '.github/workflows/government-news.yml'
            or run.get('status') != 'completed'
            or run.get('conclusion') not in ('success', 'failure')):
        raise ValueError("Government publication checkpoint is not a completed main collector")
    jobs = api(f"repos/{repository}/actions/runs/{run_id}/jobs?per_page=100").get('jobs', [])
    collect = next((job for job in jobs if job.get('name') == 'collect'), {})
    steps = {step.get('name'): step.get('conclusion') for step in collect.get('steps', [])}
    required = ('Collect, translate and classify official government news',
                'Save collection checkpoint', 'Build public dashboard')
    if collect.get('status') != 'completed' or any(steps.get(name) != 'success' for name in required):
        raise ValueError("Government source work, checkpoint and public build must have succeeded")
    return run_id


if __name__ == '__main__':
    import argparse
    import json
    import os
    import subprocess
    parser = argparse.ArgumentParser()
    parser.add_argument('--publication-checkpoint', required=True)
    args = parser.parse_args()
    def api(path):
        return json.loads(subprocess.check_output(['gh', 'api', path], text=True))
    run_id = publication_checkpoint_run(args.publication_checkpoint,
                                        os.environ['GITHUB_REPOSITORY'], api)
    print(f'run_id={run_id}')
