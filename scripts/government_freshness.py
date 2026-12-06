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
    """Keep newer live labels when a site rebuild has an equal-sized old checkpoint."""
    if saved is None or len(published["items"]) > len(saved["items"]):
        return published
    if len(published["items"]) < len(saved["items"]):
        return saved
    saved_ids={item["id"] for item in saved["items"]}
    live_ids={item["id"] for item in published["items"]}
    if saved_ids == live_ids:
        reviewed={"included", "excluded", "legacy_security_ai"}
        def reviewed_count(snapshot):
            return sum((item.get("ai_announcement") or {}).get("status") in reviewed
                       for item in snapshot["items"])
        def run_id(value):
            return int(value) if str(value).isdigit() else 0
        saved_run=run_id(saved.get("checkpoint_run_id"))
        live_run=run_id((published.get("review") or {}).get("checkpoint_run_id"))
        if (saved_run > live_run or
                (saved_run == live_run and reviewed_count(saved) > reviewed_count(published))):
            # The collector checkpoint can be newer than the still-cached
            # Pages JSON. Preserve live source metadata and replace its
            # equal-identity records with the source-reviewed checkpoint.
            chosen={**published, "items":saved["items"]}
            review=dict(published.get("review") or {})
            review["ai_announcement_archive_remaining"]=sum(
                item.get("classification_status") in {"provisional", "human_reviewed", "needs_review"}
                and item.get("ai_announcement_review_version") != 1
                for item in saved["items"])
            review["ai_announcement_archive_unattempted"]=sum(
                item.get("classification_status") in {"provisional", "human_reviewed"}
                and not item.get("source_revision_pending")
                and not item.get("ai_announcement")
                for item in saved["items"])
            review["ai_announcement_unverified"]=sum(
                (item.get("ai_announcement") or {}).get("status") == "unverified"
                for item in saved["items"])
            review["ai_announcement_reviewed_this_run"]=0
            review["checkpoint_run_id"]=saved.get("checkpoint_run_id")
            chosen["review"]=review
            return chosen
    def cutoff(snapshot):
        value = snapshot.get("as_of")
        try:
            instant = datetime.fromisoformat(value.replace("Z", "+00:00"))
            return instant if instant.tzinfo else None
        except (AttributeError, TypeError, ValueError):
            return None
    live_at, saved_at = cutoff(published), cutoff(saved)
    return published if live_at and (not saved_at or live_at >= saved_at) else saved
