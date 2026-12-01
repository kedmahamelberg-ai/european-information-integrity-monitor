"""Keep successful source checks distinct from a later site publication."""
from datetime import datetime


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
