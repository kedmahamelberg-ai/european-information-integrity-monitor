"""Compact, lossless-for-display government projection; full research feed stays separate."""
DISPLAY_FIELDS = frozenset('id country country_code url full_source_url title published_at published_date publication_precision classification_status related topics primary_narrative secondary_narratives english_summary ticker_message short_rationale confidence source_reviewed human_reviewed source_revision_pending'.split())

def display_snapshot(snapshot):
    items = snapshot.get('items', [])
    ids = [row['id'] for row in items]
    if len(ids) != len(set(ids)):
        raise ValueError('Government display projection has duplicate IDs')
    return {**{k:v for k,v in snapshot.items() if k != 'items'},
            'display_projection_version': 1,
            'items': [{k:v for k,v in row.items() if k in DISPLAY_FIELDS} for row in items]}
