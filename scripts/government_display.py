"""Compact, lossless-for-display government projection; full research feed stays separate."""
DISPLAY_FIELDS = frozenset('id country country_code url full_source_url title published_at published_date publication_precision classification_status related topics primary_narrative secondary_narratives english_summary ticker_message short_rationale confidence source_reviewed human_reviewed source_revision_pending'.split())

def announcement_flag(row):
    """Match the Brief's explicit verdict and existing security fallback."""
    if row.get('source_revision_pending'):
        return False
    ai = row.get('ai_announcement') or {}
    if ai.get('status') in ('included', 'excluded'):
        return ai['status'] == 'included' and all(
            (ai.get(key) or '').strip() for key in ('headline', 'summary', 'evidence_quote'))
    return ('artificial_intelligence' in (row.get('topics') or [])
            and row.get('translation_complete') is True
            and row.get('classification_status') in ('provisional', 'human_reviewed')
            and bool((row.get('english_summary') or '').strip()))

def display_snapshot(snapshot):
    items = snapshot.get('items', [])
    ids = [row['id'] for row in items]
    if len(ids) != len(set(ids)):
        raise ValueError('Government display projection has duplicate IDs')
    return {**{k:v for k,v in snapshot.items() if k != 'items'},
            'display_projection_version': 2,
            'items': [dict({k:v for k,v in row.items() if k in DISPLAY_FIELDS},
                           is_ai_announcement=announcement_flag(row)) for row in items]}
