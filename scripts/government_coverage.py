"""Archive reconciliation and publisher identities; no model or network calls."""
from __future__ import annotations

import datetime as dt
import re
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit, unquote
from zoneinfo import ZoneInfo
from government_source_identities import resolved_source_url

POLICY = 'official-archive-reconciliation-v1'
HISTORY_DAY = dt.date(2026, 10, 1)


def history_start(code, timezones):
    day = HISTORY_DAY
    return dt.datetime.combine(day, dt.time.min, timezones.get(code, ZoneInfo('Europe/Amsterdam'))).astimezone(dt.timezone.utc)


def discovery_window(state, code, end, timezones, requested_start=None):
    """Reconcile the whole archive daily; revisit recent dates between checks."""
    baseline = history_start(code, timezones)
    if requested_start is not None:
        if isinstance(requested_start,dt.date) and not isinstance(requested_start,dt.datetime):
            requested_start=dt.datetime.combine(requested_start,dt.time.min,
                timezones.get(code,ZoneInfo('Europe/Amsterdam'))).astimezone(dt.timezone.utc)
        return max(baseline, requested_start), requested_start <= baseline
    proof = (state.get('source_reconciliations') or {}).get(code, {})
    day = end.astimezone(ZoneInfo('Europe/Amsterdam')).date().isoformat()
    if proof.get('policy') != POLICY or proof.get('day') != day:
        return baseline, True
    cursor = (state.get('source_cursors') or {}).get(code)
    try:
        prior = dt.datetime.fromisoformat(cursor.replace('Z', '+00:00'))
        if prior.tzinfo is None:
            raise ValueError('Source cursor has no timezone')
    except (AttributeError, TypeError, ValueError):
        return baseline, True
    # Publishers can add or correct a record carrying an older publication day.
    return max(baseline, prior - dt.timedelta(days=14)), False


def normalized_url(url):
    parts = urlsplit(url)
    query = sorted((k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
                   if not k.lower().startswith('utm_') and k.lower() not in {'fbclid', 'gclid'})
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), parts.path,
                       urlencode(query), ''))


def publisher_identity(code, url):
    """Use a documented CMS ID where slugs or section paths can change."""
    url = resolved_source_url(url)
    parts = urlsplit(url)
    if code == 'MD' and parts.netloc == 'gov.md' and parts.scheme == 'https':
        if re.fullmatch(r'/index[.]php/ro/comunicate-de-presa/[a-z0-9-]+', parts.path):
            url = parts._replace(path=parts.path[len('/index.php'):]).geturl()
    if code == 'KZ' and parts.hostname == 'primeminister.kz':
        match = re.search(r'-(\d{4,8})/?$', parts.path)
        if match:
            return code + ':article:' + match.group(1)
    if code == 'SM' and parts.hostname in {'www.gov.sm', 'gov.sm'}:
        values = {k.casefold(): v for k, v in parse_qsl(parts.query)}
        ident = values.get('iditem', '')
        if re.fullmatch(r'[a-fA-F0-9-]{36}', ident):
            return code + ':article:' + ident.lower()
    if code == 'LI' and parts.hostname == 'www.regierung.li':
        match = re.search(r'/medienportal-medium/16182/(\d+)/', parts.path)
        if match:
            return code + ':article:' + match.group(1)
    if code == 'CH' and parts.hostname == 'www.admin.ch':
        match = re.fullmatch(r'/(?:de|fr|it|en)/newnsb/([A-Za-z0-9_-]+)', parts.path)
        if match:
            return code + ':article:' + match.group(1)
    if code == 'MT' and parts.hostname == 'departmentofinformation.gov.mt':
        match = re.fullmatch(r'/press-release/20\d{2}/(pr\d{6})(?:en)?(?:-\d+)?/?', parts.path, re.I)
        if match:
            return code + ':release:' + match.group(1).lower()
    if code == 'MT' and parts.hostname == 'www.gov.mt':
        match = re.fullmatch(r'/en/Government/DOI/Press Releases/Pages/(20\d{2})/\d{2}/\d{2}/(pr\d{6})(?:en)?\.aspx',
                             unquote(parts.path), re.I)
        if match and match.group(1)[2:] == match.group(2)[2:4]:
            return code + ':release:' + match.group(2).lower()
    return code + ':url:' + normalized_url(url)


def estonia_id(item):
    if item.get('country_code') != 'EE':
        return None
    parts = urlsplit(item['url'])
    value = item.get('estonia_rss_id')
    if (parts.scheme == 'https' and parts.netloc in {'valitsus.ee', 'www.valitsus.ee'}
            and parts.path.startswith('/uudised/') and isinstance(value, str)
            and re.fullmatch('[1-9][0-9]*', value)):
        return value


def govuk_id(item):
    value = item.get('govuk_content_id')
    if (item.get('country_code') == 'GB' and isinstance(value, str)
            and re.fullmatch(r'https://www\.gov\.uk/government/[a-z-]+/[a-z0-9-]+', item['url'])
            and re.fullmatch(r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}', value)):
        return value


def publisher_keys(item):
    for url in [item['url'], *(item.get('source_aliases') or [])]:
        yield publisher_identity(item['country_code'], url)
    guid = estonia_id(item)
    if guid:
        yield 'EE:rss:' + guid
    content_id = govuk_id(item)
    if content_id:
        yield 'GB:content:' + content_id


def index_records(items):
    result = {}
    priority = lambda item: (bool(item.get('human_reviewed')), bool(item.get('source_reviewed')),
                             item.get('classification_status') in {'provisional', 'human_reviewed'})
    for item in items:
        for key in publisher_keys(item):
            if key not in result or priority(item) > priority(result[key]):
                result[key] = item
    return result


def duplicate_publisher_identities(items):
    owners = {}
    duplicates = set()
    for item in items:
        if not item.get('url') or not item.get('country_code') or not item.get('id'):
            continue
        for key in publisher_keys(item):
            if key in owners and owners[key] != item['id']:
                duplicates.add(key)
            owners.setdefault(key, item['id'])
    return sorted(duplicates)


def match_record(entry, index):
    found = None
    identity = govuk_id if entry.get("country_code") == "GB" else estonia_id
    guid = identity(entry)
    for key in publisher_keys(entry):
        item = index.get(key)
        if item is None:
            continue
        if not guid:
            return item
        if identity(item) not in (None, guid) or (found is not None and found is not item):
            raise RuntimeError('News URL and publisher identity disagree')
        found = item
    return found


def register_aliases(item, entry):
    """Keep the existing ID, citation and reviewed fields; add identity evidence."""
    guid = estonia_id(entry)
    if guid and item.get('country_code') == 'EE':
        if item.setdefault('estonia_rss_id', guid) != guid:
            raise RuntimeError('Conflicting Estonian news identity')
    content_id = govuk_id(entry)
    if content_id and item.get('country_code') == 'GB':
        if item.setdefault('govuk_content_id', content_id) != content_id:
            raise RuntimeError('Conflicting GOV.UK identity')
    aliases = set(item.get('source_aliases') or [])
    aliases.update([entry['url'], *(entry.get('source_aliases') or [])])
    aliases.discard(item['url'])
    if aliases:
        item['source_aliases'] = sorted(aliases)


def known_window_records(code, items, start, end):
    result = set()
    for item in items:
        if item.get('country_code') != code:
            continue
        try:
            published = dt.datetime.fromisoformat(item['published_at'].replace('Z', '+00:00'))
        except (KeyError, TypeError, ValueError):
            continue
        if published.tzinfo and start <= published <= end:
            result.add(item['id'])
    return result


def validate_archive_window(source, entries, items, start, end, full):
    """A stale/partial archive cannot erase known coverage with a false zero."""
    if full and not entries and known_window_records(source['iso2'], items, start, end):
        raise RuntimeError('Official archive returned zero despite saved records in this window: '+source['iso2'])


def reconcile_coverage_ids(report, items):
    """Keep saved archive proofs attached to records after a verified URL merge."""
    index = index_records(items)
    for row in report.get('sources', []):
        for record in row.get('archive_records', []):
            item = index.get(publisher_identity(row['country_code'], record['url']))
            if item is not None:
                record['id'] = item['id']


def coverage_row(source, entries, index, *, full, start, end):
    unique = {}
    for item in entries:
        unique.setdefault(publisher_identity(item['country_code'], item['url']), item)
    missing = [item for item in unique.values() if match_record(item, index) is None]
    return {'country_code': source['iso2'], 'country': source['name'],
            'source_url': source['url'], 'scope_note': source.get('scope_note', ''),
            'status': 'complete' if not missing else 'missing_records',
            'policy': POLICY, 'full_reconciliation': full,
            'window_start': start.isoformat(), 'window_end': end.isoformat(),
            'archive_unique_records': len(unique),
            'retained_matching_records': len(unique)-len(missing),
            'duplicate_archive_links': len(entries)-len(unique),
            'archive_records': [{'url': item['url'], 'id': (match_record(item,index) or {}).get('id')}
                                for item in unique.values()],
            'missing_ids': [item.get('id') for item in missing],
            'missing_urls': [item['url'] for item in missing]}
