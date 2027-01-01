"""Apply confirmed government reviews to retained and public checkpoints."""

import copy
import datetime as dt
import hashlib
import json
import re
from pathlib import Path
from zoneinfo import ZoneInfo
from government_coverage import publisher_identity


SOURCE_FIELDS = (
    "url", "title", "published_at", "english_summary",
    "source_text_chars", "translated_text_chars",
)
SOURCE_EVIDENCE_FIELDS = (
    "url", "title", "published_at", "source_text_chars",
    "translated_text_chars",
)


def _matching_legacy_quote(original, followup):
    """Allow a previous summary correction only when pinned verbatim."""
    fields = {'id', 'review_origin', 'source_url', 'source_evidence_fingerprint', 'evidence_quote'}
    if set(original) == fields:
        return 'prior_summary' not in followup
    return (set(original) == fields | {'english_summary'}
            and isinstance(original['english_summary'], str)
            and bool(original['english_summary'].strip())
            and original['english_summary'] == followup.get('prior_summary'))


def load_confirmed_corrections(path):
    """Load legacy reviews plus small source-bound additions in stable order."""
    path = Path(path)
    corrections = json.loads(path.read_text()) if path.exists() else []
    if not isinstance(corrections, list):
        raise ValueError(f'Invalid government corrections: {path}')
    legacy_by_id = {row.get('id'): row for row in corrections if isinstance(row, dict)}
    added_ids = set()
    for addition in sorted((path.parent / 'government_corrections.d').glob('*.json')):
        rows = json.loads(addition.read_text())
        if (not isinstance(rows, list) or not rows
                or any(not isinstance(row, dict) or not row.get('id')
                       or row['id'] in added_ids
                       for row in rows)
                or len({row['id'] for row in rows}) != len(rows)):
            raise ValueError(f'Invalid or duplicate government correction: {addition}')
        for row in rows:
            old = legacy_by_id.get(row['id'])
            # A quote-only repair can coexist with a legacy summary or viewpoint review.
            # No labels, human edits or alternative source revisions can be merged.
            if old and row.get('sector_list_reassessment') is True:
                if (old != row.get('prior_review') or old.get('review_origin') != 'source_reviewed_agent'
                        or old.get('review_decision') != 'remove_incidental_artificial_intelligence_topic_after_full_source_review'):
                    raise ValueError(f'Stale prior AI review: {addition}')
                old['sector_review_followup'] = row
            elif old and row.get('after_sector_exclusion') is True:
                # A legacy sector-list decision owns this ID. Never replace
                # that decision with a separate quote-only correction.
                if (old.get('ai_broad_list_exclusion') is not True
                        or old.get('review_origin') != 'source_reviewed_agent'
                        or not all(row.get(k) and row[k] == old.get(k) for k in (
                            'id','source_url','review_origin','source_evidence_fingerprint',
                            'reviewed_source_sha256','reviewed_source_text'))):
                    raise ValueError(f'Incompatible prior sector exclusion: {addition}')
                old['sector_excerpt_followup'] = row
            elif old and row.get('after_topic_review') is True:
                if (old.get("review_decision") != "remove_incidental_artificial_intelligence_topic_after_full_source_review"
                        or old.get("review_origin") != "source_reviewed_agent"
                        or "topic_excerpt_followup" in old
                        or not all(row.get(k) and row[k] == old.get(k) for k in (
                            "id", "source_url", "review_origin", "source_evidence_fingerprint"))):
                    raise ValueError(f"Incompatible prior topic review: {addition}")
                old["topic_excerpt_followup"] = row
            elif old and row.get('legacy_literal_excerpt') is True:
                keys = {'id','review_origin','source_url','source_evidence_fingerprint'}
                if (set(old) - keys not in ({'viewpoints'}, {'viewpoints','ai_broad_list_followup'})
                        or old.get('review_origin') != 'source_reviewed_agent'
                        or not all(row.get(k) and row[k] == old.get(k) for k in keys)
                        or row.get('quote_context', {}).get('viewpoints') != old['viewpoints']):
                    raise ValueError(f'Incompatible prior viewpoint review: {addition}')
                old['literal_excerpt_followup'] = row
            elif (old and set(old) - {'id','review_origin','source_url',
                                         'source_evidence_fingerprint'} in ({'english_summary'}, {'viewpoints'})
                    and old.get('review_origin') == 'source_reviewed_agent'
                    and row.get('literal_evidence_only') is True
                    and row.get('review_scope') == ['evidence_quote']
                    and all(old.get(key) and old[key] == row.get(key) for key in
                            ('id','review_origin','source_url','source_evidence_fingerprint'))):
                old['literal_quote_followup'] = row
            elif (old and row.get('legacy_viewpoint_quote') is True
                  and _matching_legacy_quote(old, row)
                  and old['review_origin'] == 'source_reviewed_agent'
                  and old['evidence_quote'] == row.get('quote_context', {}).get('evidence_quote')
                  and set(row.get('quote_edits', {})) == {'viewpoints[0].evidence_quote'}
                  and all(old[k] and old[k] == row.get(k) for k in
                          ('id', 'review_origin', 'source_url', 'source_evidence_fingerprint'))):
                old['nested_quote_followup'] = row
            elif (old and row.get('legacy_role_quote') is True
                  and set(old) == {'id', 'review_origin', 'source_url',
                                   'source_evidence_fingerprint', 'viewpoints'}
                  and old['review_origin'] == 'source_reviewed_agent'
                  and old['viewpoints'] == row.get('quote_context', {}).get('viewpoints')
                  and set(row.get('quote_edits', {})) == {'roles[0].evidence_quote'}
                  and all(old[k] and old[k] == row.get(k) for k in
                          ('id', 'review_origin', 'source_url', 'source_evidence_fingerprint'))):
                old['role_quote_followup'] = row
            elif (old and row.get('legacy_issue_day') is True
                  and old.get('review_origin') == 'source_reviewed_agent'
                  and all(old.get(k) and old[k] == row.get(k) for k in
                          ('id','review_origin','source_url','source_evidence_fingerprint'))):
                old['issue_day_followup'] = row
            elif (old and row.get('id') == '7478a4055278b55bbf1c'
                  and old.get('review_origin') == 'source_reviewed_agent'
                  and old.get('review_decision') == 'remove_incidental_artificial_intelligence_topic_after_full_source_review'
                  and row.get('prior_agent_review') == old and row.get('governance_before')
                  and row.get('source_evidence_fingerprint') == old.get('source_evidence_fingerprint')):
                # Retain the superseded agent decision in the new evidence record.
                corrections[corrections.index(old)] = row
            elif (old and row.get('legacy_security_scope') is True
                  and row['id'] == 'b4287079579f46e5f20c'
                  and old.get('review_origin') == 'source_reviewed_agent'
                  and row.get('prior_apec_copy') == old
                  and all(row.get(k) == old[k] for k in ('source_url','source_evidence_fingerprint'))):
                corrections[corrections.index(old)] = row
            elif (old and row.get('legacy_security_scope') is True
                  and row['id'] == '94ff34f2f45ab9bcd36a'
                  and old.get('review_origin') == 'source_reviewed_agent'
                  and row.get('prior_data_mandate') == old
                  and all(row.get(k) == old[k] for k in ('source_url','source_evidence_fingerprint'))):
                corrections[corrections.index(old)] = row
            elif (old and row.get('legacy_security_scope') is True
                  and row['id'] == '988bc52e00995f14128a'
                  and old.get('review_origin') == 'source_reviewed_agent'
                  and row.get('prior_apec_copy') == old
                  and all(row.get(k) == old[k] for k in ('source_url','source_evidence_fingerprint','reviewed_source_sha256'))):
                corrections[corrections.index(old)] = row
            elif (old and 'summit_list_before' in row
                  and row['id'] in {'00573c386392cca9d128','2a6cab8d9ab69d09ef66'}
                  and old.get('review_origin') == 'source_reviewed_agent'
                  and row.get('prior_agent_review') == old):
                corrections[corrections.index(old)] = row
            elif (old and row.get('forum_list_review') is True
                  and row['id'] == '821f8ce01f76985583ed'
                  and old.get('review_origin') == 'source_reviewed_agent'
                  and row.get('prior_agent_review') == old):
                corrections[corrections.index(old)] = row
            elif old:
                # An independently reviewed AI verdict can follow a prior
                # source/topic repair for the same stable item. Keep both
                # checks atomic rather than replacing the older correction.
                if (row.get('ai_broad_list_exclusion') is not True
                        or old.get('ai_broad_list_followup') is not None
                        or old.get('review_origin') != 'source_reviewed_agent'
                        or any(old.get(key) != row.get(key) for key in (
                            'id', 'review_origin', 'source_url',
                            'source_evidence_fingerprint'))):
                    raise ValueError(f'Invalid or duplicate government correction: {addition}')
                old['ai_broad_list_followup'] = row
            else:
                corrections.append(row)
            added_ids.add(row['id'])
    return corrections
REVIEW_FIELDS = (
    "confidence", "topic_contract_version", "topic_review_version",
    "ai_topic_evidence_quote", "recovered_topic_evidence", "topic_evidence",
    "roles", "viewpoint_structure", "viewpoints", "evidence_status",
    "evidence_quote", "short_rationale", "ticker_message", "english_summary",
    "published_at", "published_date",
    "url", "title", "full_source_url", "source_text_chars", "source_text_sha256",
    "translated_text_chars", "translation_complete",
    "publication_precision", "source_extraction_version", "source_aliases", "source_language",
    "full_source_published_at", "original_notice_published_at", "original_notice_published_date",
)


PRIVATE_CHECKPOINT_FIELDS = frozenset({
    "text", "english_translation", "translation_checkpoint", "model_recovery_version", "ai_announcement_attempt",
    "topic_evidence", "recovered_topic_evidence", "classification_diagnostics",
})


def public_government_item(item):
    """Keep a failed revision as a source stub, never publish its unaccepted prose."""
    public={k:v for k,v in item.items() if k not in PRIVATE_CHECKPOINT_FIELDS}
    diagnostics=item.get('classification_diagnostics') or {}
    if diagnostics.get('policy_denial') is True:
        public['model_evaluation_hold']={'reason':'provider_policy_denial',
            'stage':diagnostics.get('stage'),'input_sha256':diagnostics.get('source_sha256')}
    if item.get('classification_status') == 'needs_review' and not item.get('human_reviewed'):
        from government_copy_contract import unsupported_copy_artifacts
        source = item.get('text') or item.get('english_translation') or ''
        copy = {field:item.get(field) for field in ('english_summary','ticker_message')}
        if unsupported_copy_artifacts(source, copy):
            for field in ('english_summary','ticker_message','short_rationale','evidence_quote'):
                public.pop(field,None)
    if item.get('source_revision_pending') and not item.get('human_reviewed'):
        for field in ('english_summary','ticker_message','short_rationale','evidence_quote',
                      'roles','topics','viewpoints','viewpoint_structure','related','relevance',
                      'primary_narrative','secondary_narratives','confidence','source_reviewed',
                      'translation_complete','translated_text_chars'):
            public.pop(field,None)
    return public


def source_fingerprint(item):
    """Bind a review to the saved source evidence, independent of AI labels."""
    source = {key: item.get(key) for key in SOURCE_FIELDS}
    encoded = json.dumps(source, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def armenian_english_release(item):
    return (item.get("country_code") == "AM"
            and item.get("source_language") in (None, "en")
            and bool(re.fullmatch(
                r"https://www\.primeminister\.am/en/press-release/item/20\d{2}/\d{2}/\d{2}/[^/?#]+/",
                item.get("url") or "")))


def source_evidence_fingerprint(item):
    """Bind a source review without depending on editable display copy."""
    source = {key: item.get(key) for key in SOURCE_EVIDENCE_FIELDS}
    encoded = json.dumps(source, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def source_identity_fingerprint(item):
    """Bind a repair to the stable original archive identity."""
    source = {key: item.get(key) for key in ("url", "title", "published_at")}
    encoded = json.dumps(source, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def citation_fingerprints(item, fingerprint):
    """Keep a DOI review bound to its original record after citation migration."""
    values={fingerprint(item)}
    identity=publisher_identity(item.get('country_code',''),item.get('url',''))
    if identity.startswith('MT:release:'):
        for alias in item.get('source_aliases') or []:
            if publisher_identity('MT',alias)==identity:
                values.add(fingerprint({**item,'url':alias}))
    return values


def _reviewed_diagnostics_match(correction, diagnostics, current):
    """Allow additive guard findings only after explicit review of both versions."""
    previous = diagnostics.get('copy_issues')
    if 'reviewed_diagnostic_change' not in correction:
        return current == previous
    commit = diagnostics.get('commit')
    return (isinstance(commit, str) and re.fullmatch('[a-f0-9]{40}', commit) is not None
            and isinstance(previous, list) and bool(previous)
            and len(current) > len(previous)
            and all(isinstance(issue, dict) and issue.get('field') == 'short_english_summary'
                    and issue.get('artifact') for issue in current)
            and all(issue in current for issue in previous)
            and correction['reviewed_diagnostic_change'] == {
                'commit': commit, 'saved': previous, 'current': current})


def iceland_session_terms(native, value):
    """Keep the special Iran session distinct from separately called urgent debates."""
    if not value or 'sérstakan aukafund um stöðu mannréttinda í Íran' not in native:
        return value
    return re.sub(r"\b(?:special )?emergency session (on|about|concerning) "
                  r"(?=(?:the (?:human rights situation|situation of human rights) in )?Iran\b)",
                  r"special session \1 ", value)


def administration_terms(country, native, fields):
    """Use Liechtenstein's official English name, without changing Swiss references."""
    if (country != "LI" or not re.search(r"\bLandesverwaltung\b", native, re.I)
            or re.search(r"kanton|schweiz|swiss|canton", native, re.I)):
        return fields
    def normalize(value):
        if isinstance(value, str):
            return re.sub(r"\bcantonal administration\b", "National Administration", value, flags=re.I)
        if isinstance(value, list):
            return [normalize(v) for v in value]
        if isinstance(value, dict):
            return {k: normalize(v) for k,v in value.items()}
        return value
    return normalize(fields)


def legacy_feed_exclusion(item, correction, attempt):
    """Match only independently reviewed duplicate verdicts on legacy rows.

    A human security-topic removal alone says nothing about civilian AI.
    Never change that review or supersede a later AI decision.
    """
    if (correction.get("review_decision") != "remove_artificial_intelligence_topic_after_full_source_review"
            or correction.get("review_origin") or "reviewed_ai_announcement" in correction
            or "ai_announcement" in correction or attempt
            or item.get("classification_status") != "human_reviewed"
            or not item.get("human_reviewed") or item.get("source_revision_pending")
            or item.get("ai_announcement_source_reviewed_sha256")
            or item.get("ai_announcement_review_version") != 1
            or item.get("model_evaluation_hold") or item.get("withhold_reason")
            or "artificial_intelligence" in (item.get("topics") or [])):
        return None
    path = Path(__file__).resolve().parents[1] / "data/government_legacy_ai_exclusions.json"
    pin = json.loads(path.read_text()).get(item["id"])
    if (pin and pin["url"] == item.get("url")
            and pin["source_evidence_fingerprint"] == source_evidence_fingerprint(item)
            and pin["short_rationale"] == correction.get("short_rationale") == item.get("short_rationale")
            and pin["before"] == item.get("ai_announcement")):
        return {"status": "excluded", "reason": "incidental_ai_reference"}
    return None


def reviewed_quote_patch(item, correction, *, legacy_excerpt=False, prior_viewpoints=None, prior_evidence=None, prior_topics=None):
    """Apply a complete, source-bound set of literal edits or reject the whole set."""
    body = correction.get("reviewed_source_text")
    digest = correction.get("reviewed_source_sha256")
    governance = (item.get("id") == "7478a4055278b55bbf1c"
                  and digest == "39c971dc699929d31394db6d42447776b676221439a3a2175952b75c34b50a4c"
                  and correction.get("governance_before") is not None)
    before = correction.get("quote_context")
    edits = correction.get("quote_edits")
    if not (correction.get("review_origin") == "source_reviewed_agent"
            and correction.get("source_url") == item.get("url")
            and correction.get("source_evidence_fingerprint") == source_evidence_fingerprint(item)
            and item.get("classification_status") == "provisional"
            and (not item.get("source_reviewed") or governance or
                 (legacy_excerpt and correction.get('legacy_literal_excerpt') is True
                  and 1 <= len(edits or {}) <= 2 and all(re.fullmatch(
                      r'(?:viewpoints\[[0-9]+\]\.)?evidence_quote', k) for k in edits)) or
                 (prior_topics == item.get("topics") == ["economic_financial_security", "technology_supply_chains", "diplomacy_alliances"]
                  and correction.get("after_topic_review") is True
                  and item.get("id") == "e9e967c9f48281f93739"
                  and digest == "8ffbd3835ec0f6fe0cad061049558c32c7daaa9bf2e4e820f51c56a78f2ae06c"
                  and set(edits or {}) == {"evidence_quote", "viewpoints[0].evidence_quote",
                                           "viewpoints[1].evidence_quote", "viewpoints[2].evidence_quote"}) or
                 (prior_topics == item.get("topics") == ["diplomacy_alliances", "energy"]
                  and item.get("id") == "6ae5f8dd010e7aecc2f8"
                  and digest == "6e8acc7ece4a506d6136102e85c7d7f1e45b6ad318a08e3ba9670f986881fa3a"
                  and set(edits or {}) == {"evidence_quote", "viewpoints[0].evidence_quote",
                                           "viewpoints[1].evidence_quote", "viewpoints[2].evidence_quote"}) or
                 (prior_evidence and item.get("evidence_quote") == prior_evidence
                  and correction.get("legacy_viewpoint_quote") is True
                  and set(edits or {}) == {"viewpoints[0].evidence_quote"}) or
                 (prior_viewpoints and item.get("viewpoints") == prior_viewpoints
                  and correction.get("legacy_role_quote") is True
                  and set(edits or {}) == {"roles[0].evidence_quote"}))
            and not any(item.get(k) for k in ("human_reviewed",
                "source_revision_pending", "model_evaluation_hold", "withhold_reason"))
            and isinstance(body, str) and len(body) == item.get("source_text_chars")
            and hashlib.sha256(body.encode()).hexdigest() == digest
            and item.get("source_text_sha256") in (None, digest)
            and isinstance(before, dict) and set(before) == {"evidence_quote", "roles", "viewpoints"}
            and isinstance(edits, dict) and (edits or "institutional_security_review" in correction)):
        return None
    after = copy.deepcopy(before)
    targets = {"evidence_quote": after}
    for key in ("roles", "viewpoints"):
        if not isinstance(after[key], list):
            return None
        for index, record in enumerate(after[key]):
            if not isinstance(record, dict):
                return None
            targets[f"{key}[{index}].evidence_quote"] = record
    for path, quote in edits.items():
        record = targets.get(path)
        if (not record or not record.get("evidence_quote") or not isinstance(quote, str)
                or not 12 <= len(quote.strip()) <= 500 or quote not in body):
            return None
        record["evidence_quote"] = quote
    if correction.get("review_services_attribution"):
        if (item.get("id") != "cc5193b4d8fa1965c02f"
                or digest != "41c235d51483cd0584ff17a96bc6fa734d94c6b764a89367fb973c154f06b142"
                or len(after["viewpoints"]) != 2 or after["viewpoints"][1].get("speaker") != "Yang Zhengwei"
                or "provides vital certainty" not in after["viewpoints"][1].get("evidence_quote", "")):
            return None
        after["viewpoints"][1]["summary"] = "Yang said opening China’s services sector gives global services trade greater certainty."
    expo = (item.get("id") == "cf8fa8a7501c4dcf18b5" and
            digest == "e0c807c966ccb1d40b2f6943f0bbd6b45514dfcce0295fb38d9f89dbbc0bb757")
    if expo and correction.get("speaker_copy_before"):
        if len(after["viewpoints"]) != 1 or not after["viewpoints"][0].get("speaker", "").startswith("CIIE Bureau official Xiao Lu"):
            return None
        after["viewpoints"][0]["summary"] = "The expo set records for intended deals and exhibitors. Visitor registrations exceeded last year’s figure."
    if (item.get("id"), digest) == ("dd55b9961612aa2c295e", "6d8358659a71058331795756e3ca0d5c30952a22a742b4790410759e92dcb2e9"):
        if ("dispatch_before" not in correction or len(after["viewpoints"]) != 1
                or "14.35 years" not in after["viewpoints"][0].get("evidence_quote", "")):
            return None
        after["viewpoints"][0].update(
            speaker="White paper on vocational education in China", speaker_sentiment="neutral",
            summary="New skilled workers in China had an average of 14.35 years of education.",
            target="Education of newly qualified skilled workers")
    if (item.get("id"), digest) == ("eb04eebf81fed0c2d03e", "aca61834529146b9e66e69c62d6e7268df31089effa055f45e4c20ff374be450"):
        if ("dispatch_before" not in correction or
                [r.get("entity_code") for r in after["roles"]] != ["USA", "CUB"]):
            return None
        after["roles"] = [dict(after["roles"][0], role="projecting_power",
            rationale="The White House reports that the US president ordered strikes in response to a perceived threat.")]
    if (item.get("id"), digest) == ("e2b387d34e070e22c518", "ef91421cd97d95b572268eb86490823d246d459d95693a4a7c71496601f05dff"):
        if (len(after["viewpoints"]) != 1 or after["viewpoints"][0].get("speaker") != "Ding Xuexiang"
                or "cross-border flow and efficient allocation of skills" not in after["evidence_quote"]
                or "skilled-worker mobility" not in after["viewpoints"][0].get("summary", "")):
            return None
        after["viewpoints"][0]["summary"] = (
            "Ding called for countries to align vocational education rules, share skills across borders, "
            "integrate new technologies into training and support less-developed regions.")
    if {key: item.get(key) for key in before} not in (before, after):
        return None
    patch = {**after, "source_text_sha256": digest}
    if correction.get("sector_list_review"):
        prior = {"status":"excluded", "reason":"no_ai_in_saved_monitor_record"}
        exclusion = {"status":"excluded", "reason":"passing_sector_or_agenda_list"}
        if ((item.get("id"), digest) not in {
                    ("c15fecb228fe25892d82", "e0431587b88d7ceadffa110a26a5b46013b499c195ac898619844fa7fc4e89cc"),
                    ("c1e83cb08426f6fe6a08", "e43e9025f875770a60270aa4df5ec90f660b6ca021e5b91be8453e984e4208e3"),
                    ("703ea3851905777023e4", "a23e702fba71f782e5e342bce8f31129d37b7f36fd3fd04214d44523d8f1d106"),
                    ("a71a4d529a3bcc2e3c04", "16868b36066b9ba58f4a1dc951262351d9910d4a362c009fcd47ea8008d923f4"),
                }
                or item.get("ai_announcement_review_version") != 1
                or item.get("ai_announcement_attempt") or item.get("topics")
                or (item.get("ai_announcement"), item.get("ai_announcement_source_reviewed_sha256"))
                    not in ((prior, None), (exclusion, digest))):
            return None
        patch.update(ai_announcement=exclusion, ai_announcement_source_reviewed_sha256=digest)
    if "governance_before" in correction:
        prior = correction["governance_before"]
        fields = {"topics", "secondary_narratives", "short_rationale", "ticker_message", "ai_announcement"}
        if (not governance or not item.get("source_reviewed") or not isinstance(prior, dict)
                or set(prior) != fields or item.get("topic_evidence")
                or item.get("primary_narrative") != "diplomacy_alliances"
                or prior["topics"] != ["diplomacy_alliances", "political_institutions", "space_security"]
                or prior["secondary_narratives"] != prior["topics"][1:]
                or prior["ai_announcement"].get("status") != "included"
                or prior["ai_announcement"].get("evidence_quote") !=
                    "evolving an AI governance structure based on general consensus soon"
                or prior["ai_announcement"]["evidence_quote"] not in edits.get("viewpoints[0].evidence_quote", "")):
            return None
        previous = dict(prior, topics=prior["topics"] + ["artificial_intelligence"],
                       secondary_narratives=prior["secondary_narratives"] + ["artificial_intelligence"],
                       short_rationale="Wang proposed a consensus-based AI governance structure alongside UN reform, peaceful dispute resolution and international cooperation in outer space.",
                       ticker_message="Wang Yi calls for consensus on AI governance, UN reform and peaceful dispute resolution.")
        # Accept the previous agent checkpoint only with both original excerpts repaired.
        if ({k:item.get(k) for k in fields} == previous and (item.get("source_text_sha256") != digest
                or {k:item.get(k) for k in before} != after)):
            return None
        revised = dict(previous, topics=["diplomacy_alliances", "political_institutions", "artificial_intelligence"],
                       secondary_narratives=["political_institutions", "artificial_intelligence"],
                       short_rationale="Wang urged countries to strengthen the UN Security Council’s rapid response capacity and build a consensus-based AI governance structure.")
        if {k:item.get(k) for k in fields} not in (prior, previous, revised):
            return None
        patch.update(revised)
    if "incidental_cooperation_before" in correction:
        from government_copy_contract import ai_context_only
        prior = correction["incidental_cooperation_before"]
        excluded = {"status": "excluded", "reason": "incidental_ai_reference"}
        if ((item.get("id"), digest) not in {
                ("e39b19b6bb96763130a2", "6daaf6cf46544cdbc2e5c55e953741149d19306d385b87794f4094fa43fe8934"),
                ("6874226729cb77e7f60d", "fcc49e449eda775352584d3b799843453c0dd604b86854329cd38133f50ba35b"),
                ("3c005ad190ec02d63761", "b334103e7e6c998dc2b9e3c56a4e1119227e826771e731495dc041e8b6a860d2"),
                ("547be26b4ad115bcbd86", "bd218d2f34e23be7de1c48a0884318e2d81fd85627b16d4c68b78afc41976b63"),
                ("d869bef5f27235819745", "8ea0eb5965f37bee4479abd989c049f63e59658ff55ad92942d3d03521e4d04c")}
                or item.get("ai_announcement_review_version") != 1
                or item.get("ai_announcement_attempt")
                or not isinstance(prior, dict) or prior.get("status") != "included"
                or not isinstance(prior.get("evidence_quote"), str)
                or prior["evidence_quote"] not in body or not ai_context_only(prior["evidence_quote"])
                or (item.get("ai_announcement"), item.get("ai_announcement_source_reviewed_sha256"))
                    not in ((prior, None), (excluded, digest))):
            return None
        patch.update(ai_announcement=excluded, ai_announcement_source_reviewed_sha256=digest)
    if "dispatch_before" in correction:
        prior = correction["dispatch_before"]
        key = (item.get("id"), digest)
        if key == ("c784ff7049cfa8090bea", "0184fbee9d128025fec1018c4c456504b94ada2fa6e03f2855bbed8ae0d58cfd"):
            if (not isinstance(prior, dict) or not isinstance(prior.get("ai_announcement"), dict)
                    or prior["ai_announcement"].get("status") != "included"
                    or item.get("topics") or item.get("ai_announcement_attempt")
                    or item.get("ai_announcement_source_reviewed_sha256")
                    or prior["ai_announcement"].get("evidence_quote") != patch["evidence_quote"]):
                return None
            revised = dict(
                english_summary="China announced an initiative to help workers adapt to AI. Recruitment platform Maimai reported a surge in AI job postings. Officials said China added 10.52 million urban jobs across the economy in the first nine months of 2026.",
                ai_announcement=dict(prior["ai_announcement"], summary=(
                    "Vice Minister Li Zhong said China would help workers adapt to AI. The five-year employment plan calls for creating jobs through AI applications and finding new opportunities in traditional industries.")))
        elif key == ("dad7f1c3a80f1ec405cf", "d3536dcc99571eb231d775e09121a17af2ae6285c8aa0a1d3af6defbc692ea76"):
            if (not isinstance(prior, dict) or prior.get("topics") != ["economic_financial_security", "technology_supply_chains"]
                    or item.get("topic_evidence") or item.get("recovered_topic_evidence") or not item.get("related")
                    or "key technologies remain dependent" not in patch["evidence_quote"]):
                return None
            revised = dict(topics=["technology_supply_chains"], primary_narrative="technology_supply_chains",
                secondary_narratives=[], short_rationale="China depends on other countries for some key technologies. Xi urged faster domestic innovation and wider use of homegrown products while maintaining international research ties.")
        elif key == ("dd55b9961612aa2c295e", "6d8358659a71058331795756e3ca0d5c30952a22a742b4790410759e92dcb2e9"):
            if (not isinstance(prior, dict) or not isinstance(prior.get("ai_announcement"), dict)
                    or prior["ai_announcement"].get("status") != "included" or item.get("topics")
                    or item.get("ai_announcement_attempt") or item.get("ai_announcement_review_version") != 1
                    or item.get("ai_announcement_source_reviewed_sha256") not in (None, digest)
                    or "using AI to drive reform" not in patch["evidence_quote"]):
                return None
            revised = dict(
                english_summary="China’s vocational schools supply nearly 10 million skilled workers annually, a white paper reports. In Tianjin, 45 countries released a vocational education framework developed under China’s leadership. Four Luban Workshop standards proposed by China’s education ministry take effect on April 1, 2027.",
                ticker_message="45 countries release a vocational education framework calling for AI in teaching.",
                ai_announcement_source_reviewed_sha256=digest,
                ai_announcement=dict(status="included", evidence_quote=patch["evidence_quote"],
                    headline="45 countries call for AI in vocational teaching",
                    summary="In Tianjin, 45 countries jointly released a vocational education framework that calls for using AI to improve teaching. China led its development. The framework also calls for schools and employers to develop teaching materials and build teaching teams together."))
        elif key == ("aec740c964393c8ae4f6", "f93960450046d2049bad3463155770a5e22817e66adeb4854e92a30618c40e41"):
            keep = ["technology_supply_chains", "water", "civil_protection", "climate_environment"]
            if (not isinstance(prior, dict) or prior.get("topics") != keep + ["cyber", "sovereignty_borders"]
                    or item.get("primary_narrative") != keep[0] or not item.get("related")
                    or "develop a National Strategy" not in patch["evidence_quote"]):
                return None
            revised = dict(topics=keep, secondary_narratives=keep[1:],
                ticker_message="New US law requires Commerce to develop a national supply chain strategy.",
                short_rationale="Congress requires the Commerce Department to form a working group and develop a national strategy for critical supply chains and manufacturing. Another law restricts connected vehicles and components based on origin or control. Water projects cover flood risk management, navigation, hurricane and storm damage reduction, and ecosystem restoration.")
        elif key == ("eb04eebf81fed0c2d03e", "aca61834529146b9e66e69c62d6e7268df31089effa055f45e4c20ff374be450"):
            if (not isinstance(prior, dict) or item.get("topics") != ['military_defence', 'armed_conflict', 'nuclear_cbrn', 'sovereignty_borders', 'diplomacy_alliances', 'critical_infrastructure']
                    or "ordered strikes that neutralized the danger" not in patch["evidence_quote"]):
                return None
            revised = dict(
                ticker_message="White House says Trump ordered strikes in response to a threat from Cuban drones.",
                english_summary="The White House said President Trump ordered strikes after Cuban drones threatened US communities, military bases and nuclear plants. It criticized Democrats who questioned the threat or opposed US action.",
                short_rationale="The White House reports military strikes and a threat to US territory, including military bases and nuclear power plants. It says leaders at the Shield of the Americas backed Trump’s action and jointly recognized US security concerns.")
        elif key == ("da37a41d4809bfbcbb2f", "9757a035cc1ea05b0e870922a5749900fb8d5ef7a26c7887ed958e2c8c43f4d0"):
            if (not isinstance(prior, dict) or prior.get("topics") != ["economic_financial_security", "diplomacy_alliances"]
                    or item.get("topic_evidence") or item.get("recovered_topic_evidence") or item.get("roles")
                    or "working group to conduct dialogue on tariff reduction" not in patch["evidence_quote"]):
                return None
            revised = dict(related=False, relevance="not_related", topics=[],
                primary_narrative="none_unclear", secondary_narratives=[],
                short_rationale="The working group will discuss tariff reductions. The request to avoid outside interference concerns trade remedies. Neither statement identifies a strategic vulnerability or a joint security measure.",
                ticker_message="China and Mexico agree to set up a working group to discuss tariff cuts.")
        elif key == ("d4f4edb85306eefb6d35", "8d0e922850e7e63aa3fdb4e033c1664456e9ac39df6cfbc340d0689e07a258de"):
            if (not isinstance(prior, dict) or prior.get("topics") != ["economic_financial_security", "diplomacy_alliances"]
                    or item.get("topic_evidence") or item.get("recovered_topic_evidence")
                    or "adjust its relevant tariff countermeasures" not in patch["evidence_quote"]):
                return None
            revised = dict(related=False, relevance="not_related", topics=[],
                primary_narrative="none_unclear", secondary_narratives=[],
                short_rationale="The commission aims to give businesses predictable trading conditions. The tariff extension and possible adjustments concern commercial policy. Neither a strategic vulnerability nor international security cooperation is identified.",
                english_summary="From November 10, China will extend the suspension of its additional 24% tariff on US imports for two months. The additional 10% tariff stays in place. China’s tariff commission said it would adjust countermeasures in response to US decisions.",
                ticker_message="China extends suspension of the additional 24% tariff on US imports for two months.")
        elif key == ("d2c4c968d93537053596", "0e51d44f192d575849a707445bc5828f133075e83d59b0917c2ae46da846bc60"):
            if (not isinstance(prior, dict) or item.get("primary_narrative") != "energy"
                    or prior.get("topics") != ["energy", "technology_supply_chains", "climate_environment"]
                    or item.get("topic_evidence") or item.get("recovered_topic_evidence")
                    or "stronger safety management" not in patch["evidence_quote"]):
                return None
            revised = dict(topics=["energy", "technology_supply_chains"],
                secondary_narratives=["technology_supply_chains"],
                short_rationale="The hydrogen pilots call for stronger project safety management. Cities are urged to strengthen industrial and supply chains by improving domestic circulation and avoiding local protectionism. The potential emissions benefit depends on using renewable electricity.",
                ticker_message="China approves four-year hydrogen pilots in five city clusters and calls for stronger safety management.")
        elif key == ("d03173faab0fb75bf631", "d0f5ffaf3c98c87e992c547201a6cb136f81ed23b778fdb0a0b1f103f2fd9ba5"):
            if (not isinstance(prior, dict) or prior.get("topics") != [] or item.get("topic_evidence")
                    or "formulated guiding principles to enhance the resilience of food systems" not in patch["evidence_quote"]):
                return None
            revised = dict(related=True, relevance="related", topics=["food_security"],
                primary_narrative="food_security", secondary_narratives=[],
                short_rationale="APEC members formulated guiding principles to strengthen food systems in response to regional food security needs. The separate AI cooperation plan concerns economic growth.",
                english_summary="Ahead of the November 18–19 leaders’ meeting in Shenzhen, APEC members formulated principles to strengthen food systems and outlined a vision for digital and AI cooperation. China expects leaders to adopt a declaration at the meeting.")
        elif key == ("c80515d9194fc81242ae", "e2bd3dec70164bb74e5b12ee7097edd5ab937b0f66855b7fdbd27cad5cd94240"):
            if (not isinstance(prior, dict) or prior.get("topics") != [] or item.get("topic_evidence")
                    or "combating the Ebola epidemic" not in patch["evidence_quote"]):
                return None
            revised = dict(related=True, relevance="related", topics=["health_biosecurity"],
                primary_narrative="health_biosecurity", secondary_narratives=[],
                short_rationale="Bounda acknowledged Chinese assistance to Africa in fighting the Ebola epidemic. This describes a response to a specific public health threat. The AI organization appears only as a forum for coordination.",
                english_summary="Wang Yi and Constant-Serge Bounda discussed the 2027 China-Africa ministerial conference and cooperation through multilateral institutions. Bounda reaffirmed the Republic of the Congo’s support for the one-China principle and thanked China for helping Africa combat Ebola.")
        else:
            return None
        if set(prior) != set(revised) or {k: item.get(k) for k in revised} not in (prior, revised):
            return None
        patch.update(revised)
    if "speaker_copy_before" in correction:
        prior_copy = correction["speaker_copy_before"]
        key = (item.get("id"), digest)
        if key == ("cdf753c04cf54b5e92a3", "ede26890790ed1add86ff7af12fc7797940b5034d0feff3cc38918a9dab9f105"):
            if item.get("topics") != ["sovereignty_borders", "maritime_security", "diplomacy_alliances"]:
                return None
            revised = dict(
                english_summary="Wang Yi urged the Philippines to uphold its one-China policy and exercise caution on maritime issues. Ma. Theresa Lazaro reaffirmed the policy and backed talks on maritime issues. Both ministers agreed to maintain dialogue and oppose interference.",
                short_rationale="Wang asserted China’s sovereignty and territorial integrity and alleged interference by Philippine politicians. Lazaro proposed dialogue on maritime issues. Both sides agreed to maintain diplomatic contact, oppose interference and manage differences.",
                ticker_message="Wang urges maritime caution and Lazaro backs dialogue as China and the Philippines agree to keep talking.")
            # Accept the previous published wording only as an intact, source-bound set.
            if (item.get("source_text_sha256") == digest
                    and {k: item.get(k) for k in revised} == revised):
                prior_copy = revised.copy()
            revised.update(
                english_summary="Wang Yi urged the Philippines to uphold its one-China policy and exercise caution on maritime issues. Lazaro reaffirmed the policy and backed dialogue. Both sides agreed to work together to eliminate internal and external interference.",
                short_rationale="Wang asserted China’s sovereignty and territorial integrity and alleged interference by Philippine politicians. Lazaro backed maritime dialogue. Both sides agreed to work together to eliminate internal and external interference and oppose malicious provocations or conduct aimed at undermining diplomatic engagement.")
            if (item.get("source_text_sha256") == digest
                    and {k: item.get(k) for k in revised} == revised):
                prior_copy = revised.copy()
            revised.update(
                english_summary="Wang Yi urged the Philippines to exercise caution on maritime issues. Lazaro reaffirmed the Philippines’ one-China policy and backed dialogue. Both sides agreed to work together to eliminate internal and external interference and oppose malicious provocations or conduct aimed at undermining diplomatic engagement.",
                short_rationale="Wang asserted China’s sovereignty and territorial integrity. He accused a few Philippine politicians of repeatedly attacking and smearing China out of political prejudice and self-interest. Lazaro backed maritime dialogue. Both sides agreed to work together to eliminate internal and external interference and oppose malicious provocations or conduct aimed at undermining diplomatic engagement.")
        elif expo:
            quote = "German engineering giant Bosch made the global debut of an AI-powered home climate control system that optimizes temperature and energy use."
            if (quote not in body or item.get("topics") or item.get("ai_announcement_attempt")
                    or item.get("ai_announcement_review_version") != 1
                    or not isinstance(prior_copy, dict)
                    or prior_copy.get("ai_announcement") != {"status":"excluded","reason":"no_ai_in_saved_monitor_record"}
                    or prior_copy.get("ai_announcement_source_reviewed_sha256") is not None):
                return None
            revised = dict(
                english_summary="The China International Import Expo reported a record $85.45 billion in intended deals and a record 4,142 exhibitors. Visitor registrations exceeded 470,000, up from last year. Bosch unveiled an AI system for home climate control.",
                ticker_message="Shanghai import expo reports a record $85.45 billion in intended deals and 4,142 exhibitors.",
                ai_announcement_source_reviewed_sha256=digest,
                ai_announcement=dict(status="included", evidence_quote=quote,
                    headline="Bosch debuts AI home climate control at Shanghai import expo",
                    summary="Bosch unveiled an AI system designed to optimize temperature and energy use in homes. The product made its global debut at the China International Import Expo in Shanghai."))
        elif key == ("dd7c0fda11ff9e3c12c0", "546472bd5f3cebe4671ee9506550c277386fb6366857b3d572abaf73296dd120"):
            revised = {"ticker_message": "China and Switzerland sign a protocol to upgrade their free trade agreement, pending domestic approval."}
        elif key == ("d749d917372d605b8d94", "62d38a88b204f906c31b5032e8f0990760a1da8a0e02bf5dc3c8c771df483650"):
            revised = {"ticker_message": "Huanggang Port expects joint inspections to cut clearance times from roughly 30 to five minutes."}
        elif key == ("ca15236e2ba8e00eb87f", "2bc3ba4900de4466a48fdfb23de0dcec6fd269188de651d01c570ebd3e857f8e"):
            revised = {"ticker_message": "Xi calls for peaceful space cooperation as Zardari praises the joint China–Pakistan mission."}
        elif key == ("735efb5ddcc08b31fe72", "90c29ba0443f470510910669c345aa5fbcfff15b919756dab62b7bf201638ca1"):
            previous = {"ticker_message": "Xi calls for nuclear disarmament, backs energy market stability and opposes supply chain disruption."}
            if item.get("ticker_message") == previous["ticker_message"] and item.get("source_text_sha256") == digest:
                prior_copy = previous
            revised = {"ticker_message": "Xi backs nuclear disarmament and energy market stability, opposing disruption of industrial and supply chains."}
        elif key == ("c15fecb228fe25892d82", "e0431587b88d7ceadffa110a26a5b46013b499c195ac898619844fa7fc4e89cc"):
            revised = {
                "english_summary": ("In Beijing, Xi Jinping called for closer cooperation with Germany and fair treatment for Chinese businesses. "
                                    "German President Frank-Walter Steinmeier backed dialogue on trade disputes and called for upholding the UN Charter and international law."),
            }
        elif key == ("a4d58aa3f3e9bf0c629f", "caa0568b5d04af9347ec26c07df30744c1052f12deb3c0537067fd35157ee1a8"):
            revised = {"ticker_message": "Li urges SCO cooperation on energy security, stable global supply chains and resilient international transport corridors."}
        elif key == ("63fc7c438f00a636dc29", "fbdb0ccc84f346e55bbe8fd5867d75a1d949421d4d0f03ecd960d70fcb1c3798"):
            revised = {
                "english_summary": ("In Beijing, Wang Yi thanked Djibouti for backing the one-China principle "
                                    "and offered cooperation to ease regional tensions. Djibouti’s foreign minister "
                                    "Abdoulkader Houssein Omar supported dialogue and peaceful dispute resolution."),
                "ticker_message": "Wang Yi offers to work with Djibouti to ease regional tensions.",
            }
        elif key == ("577e4dd0b58950bcd532", "25823ca0a0b6aafa0325c406be1c8d4c95399b29a3f864476ccd4dc8b8b89d9e"):
            revised = {
                "english_summary": ("Chinese Commerce Minister Wang Wentao urged APEC members to support free trade "
                                    "and innovation and coordinate digital trade rules. He warned of growing risks "
                                    "of fragmentation in industrial and supply chains. Wang Yi co-chaired the meeting."),
                "ticker_message": "Wang Wentao urges APEC members to support free trade and coordinate digital trade rules.",
            }
        elif key == ("e6c175cf774ced37dd63", "edd1f7ed4d832c7b5a9b42aca6599ad74c7f640470494266ff241e9298d968f6"):
            if item.get("topics") != []:
                return None
            revised = dict(english_summary=(
                "In Beijing, Chinese Foreign Minister Wang Yi called for dialogue to resolve China-Europe differences. "
                "Slovak Foreign Minister Juraj Blanar pledged to help Chinese companies invest in Slovakia "
                "and backed closer exchanges and cooperation between China and Central and Eastern Europe."))
        elif key == ("e7db014b3866aaf95f87", "f7e5229722f89fb2474927b473df97511ac461d8666fc5cf49603d405fb54422"):
            if (item.get("primary_narrative") != "civil_protection" or item.get("topic_evidence")
                    or prior_copy != dict(topics=["civil_protection", "critical_infrastructure"],
                                          secondary_narratives=["critical_infrastructure"])):
                return None
            revised = dict(topics=["civil_protection"], secondary_narratives=[])
        else:
            return None
        if (not isinstance(prior_copy, dict) or set(prior_copy) != set(revised)
                or {key: item.get(key) for key in revised} not in (prior_copy, revised)):
            return None
        patch.update(revised)
    if "civilian_summit_before" in correction:
        # Legacy hybrid-4 conflated an AI position with a security action.
        # Require the exact source, former labels and independent AI decision.
        prior = correction["civilian_summit_before"]
        fields = {"related", "relevance", "topics", "primary_narrative", "secondary_narratives",
                  "short_rationale", "ai_announcement", "ai_announcement_source_reviewed_sha256"}
        if item.get("id") == "a5b20dbff694aaba6c32":
            fields.update({"english_summary", "ticker_message"})
        if (not isinstance(prior, dict) or set(prior) != fields or before["roles"]
                or item.get("topic_evidence") or item.get("ai_announcement_attempt")
                or item.get("classifier_prompt_version") != "government-hybrid-4"
                or item.get("ai_announcement_review_version") != 1
                or prior["ai_announcement_source_reviewed_sha256"] is not None):
            return None
        revised = dict(related=False, relevance="not_related", topics=[],
                       primary_narrative="none_unclear", secondary_narratives=[])
        if (item.get("id"), digest) == ("a4db83995e5414b97cb7", "b325f2907aa098e9f5e3512b38e210df93ada2057f0a76344284f796dc88210b"):
            if (prior["topics"] != ["artificial_intelligence", "energy", "diplomacy_alliances"]
                    or prior["ai_announcement"] != {"status":"legacy_security_ai","reason":"existing_ai_topic"}
                    or set(edits) != {"evidence_quote", "viewpoints[0].evidence_quote", "viewpoints[1].evidence_quote"}
                    or "boost cooperation" not in after["evidence_quote"]
                    or "accelerate cooperation" not in after["viewpoints"][1]["evidence_quote"]):
                return None
            revised.update(short_rationale="Li and Albanese each backed closer commercial and technological cooperation. Neither identified a security risk or protective action.",
                           ai_announcement_source_reviewed_sha256=digest,
                           ai_announcement=dict(status="included", evidence_quote=after["evidence_quote"],
                               headline="Li and Albanese back closer China–Australia cooperation on AI",
                               summary="At their Beijing meeting, Li Qiang called for closer cooperation on AI and green development. Anthony Albanese said Australia wanted to accelerate work with China on AI, clean energy and electric vehicles."))
        elif (item.get("id"), digest) == ("a5b20dbff694aaba6c32", "64f3f28f268d1bd1d10e612248b4213e8199abc58dd7a14291ebb14b3392181d"):
            if (prior["topics"] != ["artificial_intelligence", "diplomacy_alliances"]
                    or prior["ai_announcement"] != {"status":"legacy_security_ai","reason":"existing_ai_topic"}
                    or set(edits) != {"evidence_quote", "viewpoints[0].evidence_quote", "viewpoints[1].evidence_quote"}
                    or "China is willing" not in after["evidence_quote"]
                    or "Singapore is willing" not in after["viewpoints"][1]["evidence_quote"]):
                return None
            summary = ("Ding Xuexiang proposed expanding China’s cooperation with Singapore on AI, digital technology and green industries. "
                       "Gan Kim Yong backed closer work on AI, services and connectivity. The meetings produced 29 outcomes across several fields.")
            revised.update(short_rationale="Both speakers proposed closer civilian cooperation on AI. Neither described a security measure or alliance.",
                           english_summary=summary,
                           ticker_message="Ding and Gan back closer cooperation between China and Singapore on AI and the digital economy.",
                           ai_announcement_source_reviewed_sha256=digest,
                           ai_announcement=dict(status="included", evidence_quote=after["evidence_quote"],
                               headline="China and Singapore seek closer cooperation on AI",
                               summary=summary))
        elif (item.get("id"), digest) == ("a532960779f643fcc95a", "f93a2c5145e66a389c63c7b9e35c01ede90de8ff36bb79c3374c8c0721a2b756"):
            if (prior["topics"] != ["diplomacy_alliances", "economic_financial_security", "technology_supply_chains",
                                    "energy", "food_security", "health_biosecurity", "climate_environment"]
                    or set(edits) != {"evidence_quote"} or prior["ai_announcement"].get("status") != "included"
                    or prior["ai_announcement"].get("evidence_quote") != after["evidence_quote"]):
                return None
            revised.update(short_rationale="Xi promoted trade, AI cooperation and green growth. His calls for dialogue and steady supply chains identified no specific threat or protective measure.")
        else:
            return None
        accepted = [prior, {**prior, **revised}]
        if item["id"] in {"a4db83995e5414b97cb7", "a5b20dbff694aaba6c32"}:
            from government_copy_contract import ai_context_only
            if not ai_context_only(revised["ai_announcement"]["evidence_quote"]):
                return None
            revised["ai_announcement"] = dict(status="excluded", reason="passing_sector_or_agenda_list")
            if item["id"] == "a5b20dbff694aaba6c32":
                revised.update(
                    english_summary="Ding Xuexiang and Gan Kim Yong chaired four China–Singapore meetings. The meetings produced 29 outcomes across fields including finance and health. Both officials listed AI among areas for closer cooperation.",
                    ticker_message="China and Singapore report 29 outcomes from four bilateral meetings.")
            accepted.append({**prior, **revised})
        if {k:item.get(k) for k in fields} not in accepted:
            return None
        patch.update(revised)
    if "green_market_before" in correction:
        # A quantified mitigation measure can coexist with ordinary energy trading.
        prior = correction["green_market_before"]
        fields = {"topics", "primary_narrative", "secondary_narratives", "short_rationale"}
        if (item.get("id") != "a656dd0e63ec91e04940"
                or digest != "436dece156c94928636fb2196593aad4bab513a83aef38967443fd9de0b26227"
                or not isinstance(prior, dict) or set(prior) != fields
                or prior["topics"] != ["energy", "climate_environment"]
                or item.get("topic_evidence") or before["roles"] or item.get("related") is not True
                or set(edits) != {"evidence_quote", "viewpoints[0].evidence_quote"}
                or "carbon dioxide emissions" not in after["evidence_quote"]):
            return None
        revised = dict(topics=["climate_environment"], primary_narrative="climate_environment",
                       secondary_narratives=[],
                       short_rationale="State Grid estimates the carbon savings from replacing fossil generation with renewable power. The trading rules simplify purchases without identifying a threat to electricity supply.")
        if {key:item.get(key) for key in fields} not in (prior, revised):
            return None
        patch.update(revised)
    if "telecom_before" in correction:
        prior = correction["telecom_before"]
        fields = {"topics", "primary_narrative", "secondary_narratives", "short_rationale", "ticker_message"}
        if (item.get("id") != "ac7e03a2c893359b2aee"
                or digest != "0c2ff7674959b963c6619ea6596dc70f334aa7b965b43858ea032924d6eeed55"
                or not isinstance(prior, dict) or set(prior) != fields
                or prior["topics"] != ["cyber", "information_influence", "terrorism_organised_crime", "diplomacy_alliances"]
                or item.get("topic_evidence") or before["roles"] or item.get("related") is not True
                or set(edits) != {"evidence_quote", "viewpoints[0].evidence_quote", "viewpoints[1].evidence_quote"}):
            return None
        revised = dict(topics=["cyber", "terrorism_organised_crime", "diplomacy_alliances"],
                       primary_narrative="cyber", secondary_narratives=["terrorism_organised_crime", "diplomacy_alliances"],
                       ticker_message="Wang urges cooperation against telecom and online fraud. Quang backs closer security coordination.",
                       short_rationale="Wang called for bilateral law enforcement against telecom and online fraud. Quang supported closer security coordination. The ministers identified no influence operation.")
        if {key:item.get(key) for key in fields} not in (prior, revised):
            return None
        patch.update(revised)
    if "crossing_scope_before" in correction:
        # Keep the original label decision and literal excerpts bound together.
        # Neither a border crossing nor broad cooperation establishes a
        # protective measure, essential service or security agreement.
        prior = correction["crossing_scope_before"]
        fields = {"related","relevance","topics","primary_narrative","secondary_narratives","short_rationale"}
        if (item.get("id") != "a43b0ef775423fa9cb9d"
                or digest != "4066ecef2d1d86d2db7cefd71c3df4b1ed117a65d0e70377358000972bb85402"
                or not isinstance(prior, dict) or set(prior) != fields
                or prior["topics"] != ["critical_infrastructure","diplomacy_alliances"]
                or item.get("topic_evidence") or before["roles"]
                or set(edits) != {"evidence_quote","viewpoints[0].evidence_quote"}):
            return None
        revised = dict(related=False, relevance="not_related", topics=[],
                       primary_narrative="none_unclear", secondary_narratives=[],
                       short_rationale="Li promoted trade, travel and closer bilateral ties. He described no essential service dependent on the bridge or specific joint security measure.")
        if {k:item.get(k) for k in fields} not in (prior, revised):
            return None
        patch.update(revised)
    if "institutional_security_review" in correction:
        # Keep the second decision independent from the evidence-only review.
        prior = correction["institutional_security_review"]
        fields = {"topics", "primary_narrative", "secondary_narratives", "short_rationale"}
        if not (isinstance(prior, dict) and set(prior) == fields
                and item.get("country_code") == "CA" and item.get("related") is True
                and item.get("url", "").startswith("https://www.canada.ca/en/correctional-service/news/")
                and any(phrase in body for phrase in ("CSC is heightening measures to prevent contraband",
                    "CSC has heightened measures to prevent contraband"))
                and "may threaten the safety and security of visitors, inmates, and staff" in body
                and isinstance(prior.get("topics"), list)
                and "terrorism_organised_crime" in prior["topics"]
                and set(prior["topics"]) <= {"other_security", "terrorism_organised_crime", "health_biosecurity", "cyber",
                                             "critical_infrastructure", "civil_protection"}
                and not item.get("topic_evidence")):
            return None
        reviewed = dict(topics=["other_security"], primary_narrative="other_security",
                        secondary_narratives=[],
                        short_rationale="Correctional Service Canada describes searches and contraband controls to protect visitors, inmates and staff at federal institutions.")
        if {key: item.get(key) for key in fields} not in (prior, reviewed):
            return None
        if "institutional_ticker" in correction:
            ticker = correction["institutional_ticker"]
            if not (isinstance(ticker, dict) and set(ticker) == {"before", "after"}
                    and isinstance(ticker["before"], str) and ticker["before"].strip()
                    and isinstance(ticker["after"], str) and 1 <= len(ticker["after"].split()) <= 18
                    and item.get("ticker_message") in (ticker["before"], ticker["after"])):
                return None
            reviewed["ticker_message"] = ticker["after"]
        if "institutional_summary" in correction:
            summary = correction["institutional_summary"]
            if not (isinstance(summary, dict) and set(summary) == {"before", "after"}
                    and isinstance(summary["before"], str) and summary["before"].strip()
                    and isinstance(summary["after"], str) and 1 <= len(summary["after"].split()) <= 45
                    and item.get("english_summary") in (summary["before"], summary["after"])
                    and "estimated institutional value" in body
                    and "estimated institutional value" in summary["after"]
                    and re.findall(r"\$[\d,]+", summary["after"]) == re.findall(r"\$[\d,]+", body)):
                return None
            reviewed["english_summary"] = summary["after"]
        patch.update(reviewed)
    return patch


def _prior_copy_matches(item, keys, digest):
    """Match only the previously published machine copy before a wording revision."""
    values = {key: item.get(key) for key in keys}
    return hashlib.sha256(json.dumps(values, sort_keys=True, ensure_ascii=False).encode()).hexdigest() == digest


def apply_confirmed_corrections(items, corrections, *, public=False):
    """Mutate matching items and return (applied IDs, stale IDs)."""
    by_id = {correction["id"]: correction for correction in corrections
             if correction.get("id")}
    applied, stale = [], []
    for item in items:
        retained_ai_attempt = item.get("ai_announcement_attempt") or {}
        diagnostics_before_projection = item.get('classification_diagnostics') or {}
        retained_body = item.get('text')
        if public:
            for field in PRIVATE_CHECKPOINT_FIELDS:
                item.pop(field, None)
        correction = by_id.get(item.get("id"))
        if not correction:
            continue
        if "summit_list_before" in correction:
            from government_copy_contract import ai_context_only
            before = correction["summit_list_before"]
            body = correction["reviewed_source_text"]
            digest = hashlib.sha256(body.encode()).hexdigest()
            if ((item["id"], digest) not in {
                    ("00573c386392cca9d128", "12c0e41f6f50ca99f613e54ebf27056c7449b95a1dace535a117891d08c67e1d"),
                    ("2a6cab8d9ab69d09ef66", "ce7b723525f60b66ebe4c6d0823119b9cc79c175d8cf46e9a54c345fb87dbbde")}
                    or correction["review_origin"] != "source_reviewed_agent"
                    or correction["source_url"] != item["url"]
                    or correction["reviewed_source_sha256"] != digest
                    or item.get("human_reviewed") or item.get("source_revision_pending")
                    or retained_ai_attempt or diagnostics_before_projection or retained_body
                    or before["ai_announcement"]["evidence_quote"] not in body
                    or not ai_context_only(before["ai_announcement"]["evidence_quote"])):
                stale.append(item["id"])
                continue
            after = copy.deepcopy(before)
            if item["id"] == "00573c386392cca9d128":
                crime = body[body.index("Thailand will introduce"):body.index(" Anutin also expressed")]
                after["viewpoints"][0]["evidence_quote"] = before["ai_announcement"]["evidence_quote"]
                after["viewpoints"][1]["evidence_quote"] = crime
                after.update(topics=["terrorism_organised_crime"], primary_narrative="terrorism_organised_crime",
                    secondary_narratives=[], evidence_quote=crime,
                    short_rationale="Anutin pledged to combat transnational crime and protect investors. Li listed AI and clean energy as areas for growth and proposed industrial integration to improve competitiveness.",
                    ticker_message="Thailand pledges to combat transnational crime and protect investors at a Bangkok business symposium.",
                    english_summary="Thai Prime Minister Anutin Charnvirakul pledged to combat transnational crime and protect investors. At the Bangkok symposium, Chinese Premier Li Qiang urged businesses to coordinate industrial supply chains and expand into new markets.")
            else:
                after["viewpoints"][1]["evidence_quote"] = body[body.index("Anwar said the Taiwan"):body.index(" Malaysia will also")]
                after.update(topics=["sovereignty_borders","diplomacy_alliances"],
                    secondary_narratives=["diplomacy_alliances"],
                    short_rationale="Xi urged mutual support for national sovereignty and security. Anwar reaffirmed the one-China policy and backed strategic coordination. He mentioned project operations and listed AI as an example of future cooperation.")
            after.update(source_text_sha256=digest, ai_announcement_source_reviewed_sha256=digest,
                         ai_announcement=dict(status="excluded", reason="passing_sector_or_agenda_list"))
            if item not in (before, after) or any(x["evidence_quote"] not in body for x in [after, *after["viewpoints"]]):
                stale.append(item["id"])
                continue
            item.update(after)
            applied.append(item["id"])
            continue
        if "shenzhen_before" in correction:
            from government_copy_contract import ai_context_only
            before = correction["shenzhen_before"]
            body = correction["reviewed_source_text"]
            digest = "fbd5eca0dfd724462e90bdd253a601914697e5ace7e62b1692657d91f466850a"
            if (item["id"] != "ac361a3d112955c5c078"
                    or correction["review_origin"] != "source_reviewed_agent"
                    or correction["source_url"] != item["url"]
                    or correction["reviewed_source_sha256"] != digest
                    or hashlib.sha256(body.encode()).hexdigest() != digest
                    or source_evidence_fingerprint(before) != correction["source_evidence_fingerprint"]
                    or before["topics"] != ["diplomacy_alliances"]
                    or before["ai_announcement"]["evidence_quote"] not in body
                    or not ai_context_only(before["ai_announcement"]["evidence_quote"])
                    or item.get("human_reviewed") or item.get("source_revision_pending")
                    or item.get("ai_announcement_attempt") or item.get("model_evaluation_hold")
                    or item.get("withhold_reason")):
                stale.append(item["id"])
                continue
            xi = body[body.index("He also emphasized"):body.index(" Albanese said that")]
            albanese = body[body.index("He said that Australia"):body.rindex(" Chinese President Xi")]
            after = dict(before, evidence_quote=xi, source_text_chars=len(body),
                         translated_text_chars=len(body), source_text_sha256=digest, source_reviewed=True,
                         ai_announcement_source_reviewed_sha256=digest,
                         ai_announcement=dict(status="excluded", reason="passing_sector_or_agenda_list"),
                         viewpoint_structure="multiple_viewpoints", viewpoints=[
                             dict(before["viewpoints"][0], evidence_quote=xi),
                             dict(speaker="Australian Prime Minister Anthony Albanese",
                                  target="Australia–China cooperation", speaker_sentiment="positive",
                                  summary="Albanese backed closer exchanges and practical cooperation in trade, investment and AI.",
                                  evidence_quote=albanese)])
            if item not in (before, after):
                stale.append(item["id"])
                continue
            item.update(after)
            applied.append(item["id"])
            continue
        if correction.get('civilian_facility_bid') is True:
            # One bilingual source with a separate, valid civilian AI decision.
            digest = 'd1b396f928408cf28ab5231c31903ebe6d430bd0609154ca4fdd7c88ce836a9a'
            original = correction.get('reviewed_source_text', '')
            prior = correction.get('before', {})
            after = dict(prior, relevance='not_related', related=False, topics=[],
                         primary_narrative='none_unclear', secondary_narratives=[],
                         ai_topic_evidence_quote=None,
                         short_rationale='Portugal submitted a bid to host an AI facility. The ministry describes the European evaluation process without identifying a security risk, strategic dependency or protective measure.')
            if (item['id'] != '3de11fe268505231ff8f' or item.get('country_code') != 'PT'
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or correction.get('source_url') != item.get('url')
                    or correction.get('source_evidence_fingerprint') != source_evidence_fingerprint(item)
                    or correction.get('reviewed_source_sha256') != digest
                    or hashlib.sha256(original.encode()).hexdigest() != digest
                    or item.get('source_text_sha256') not in (None, digest)
                    or item.get('classification_status') != 'provisional'
                    or any(item.get(k) for k in ('human_reviewed','source_revision_pending','withhold_reason','model_evaluation_hold'))
                    or set(prior) != {'topics','primary_narrative','secondary_narratives','related',
                                      'relevance','ai_topic_evidence_quote','short_rationale','roles',
                                      'viewpoints','ai_announcement','evidence_quote','english_summary','ticker_message'}
                    or prior.get('topics') != ['artificial_intelligence']
                    or prior.get('ai_announcement', {}).get('status') != 'included'
                    or {k:item.get(k) for k in after} not in (prior, after)
                    or (item.get('source_reviewed') and item.get('topics'))
                    or item.get('recovered_topic_evidence') not in (None, {}, {'artificial_intelligence': prior['evidence_quote']})):
                stale.append(item['id'])
                continue
            item.update(after, source_reviewed=True, source_text_sha256=digest)
            item.pop('ai_topic_evidence_quote', None)
            item.pop('recovered_topic_evidence', None)
            applied.append(item['id'])
            continue
        if correction.get('reviewed_quote_failure') is True:
            # The legacy checkpoint retained the exact English input and
            # rejection code but no usable classifier output. Accept only the
            # individually reviewed replacement, leaving private history intact.
            from collect_government_news import source_contains_quotes, viewpoint_structure_issues
            before = correction['before']
            body = correction['reviewed_source_text']
            digest = correction['reviewed_source_sha256']
            labels = correction['reviewed_labels']
            after = dict(before, **labels, source_text_chars=len(body),
                         translated_text_chars=len(body), translation_complete=True,
                         source_text_sha256=digest, source_reviewed=True, human_reviewed=False,
                         classification_status='provisional', related=False, relevance='not_related',
                         primary_narrative='none_unclear', secondary_narratives=[], topics=[], roles=[])
            after.pop('classification_error', None)
            snapshot = {k:v for k,v in item.items() if k not in PRIVATE_CHECKPOINT_FIELDS}
            if (item['id'] != '99b58384aeafdccdc9e0'
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or before.get('classification_status') != 'needs_review'
                    or before.get('classification_error') != 'evidence_quote_not_in_supplied_source'
                    or before.get('source_reviewed') or item.get('human_reviewed')
                    or snapshot not in (before,after)
                    or any(item.get(k) for k in ('model_evaluation_hold','source_revision_pending','withhold_reason'))
                    or retained_ai_attempt or diagnostics_before_projection
                    or retained_body not in (None,body)
                    or (not public and item.get('english_translation') != body)
                    or digest != '0650e2dc160d1a641b31b69abf8ff19da94279b0cfcc6c8897587b229ec0a097'
                    or hashlib.sha256(body.encode()).hexdigest() != digest
                    or item['url'] != correction['source_url']
                    or source_evidence_fingerprint(before) != correction['source_evidence_fingerprint']
                    or set(labels) != {'evidence_quote','evidence_status','short_rationale',
                                       'viewpoint_structure','viewpoints','ticker_message'}
                    or not source_contains_quotes(body, after)
                    or viewpoint_structure_issues(after)
                    or not all(v.get('evidence_quote') and v['evidence_quote'] in body
                               for v in [after, *after['viewpoints'], after['ai_announcement']])):
                stale.append(item['id'])
                continue
            item.pop('classification_error', None)
            item.update(after)
            applied.append(item['id'])
            continue
        if correction.get('legacy_security_scope') is True:
            # Early records inherited a civilian AI verdict from a security
            # topic. Require the exact reviewed input and a separate AI test.
            digest = correction.get('reviewed_source_sha256')
            body = correction.get('reviewed_source_text')
            prior = correction.get('before')
            fields = {'relevance','related','topics','primary_narrative','secondary_narratives',
                      'short_rationale','roles','viewpoints','evidence_quote','ai_announcement',
                      'ai_announcement_review_version'}
            if (not isinstance(prior,dict) or set(prior) != fields
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or item.get('country_code') != 'CN' or item.get('classification_status') != 'provisional'
                    or item.get('url') != correction.get('source_url')
                    or correction.get('source_evidence_fingerprint') != source_evidence_fingerprint(item)
                    or not isinstance(body,str) or len(body) != item.get('source_text_chars')
                    or hashlib.sha256(body.encode()).hexdigest() != digest
                    or item.get('source_text_sha256') not in (None,digest)
                    or any(item.get(k) for k in ('human_reviewed','topic_evidence','source_revision_pending',
                        'source_revision_sha256','ai_announcement_attempt','model_evaluation_hold','withhold_reason'))):
                stale.append(item['id'])
                continue
            revised = copy.deepcopy(prior)
            key = (item['id'],digest)
            # A national data mandate alone establishes no dependency on
            # essential services. Bind this reassessment to the prior agent
            # decision so an unrelated reviewed record cannot be reopened.
            mandate = correction.get('prior_data_mandate') or {}
            reassessed = (key == ('94ff34f2f45ab9bcd36a','baf13eaabd0e5e4bda5bdb4c38caa83345a7c49f4b3d1cb592afa99c22b70e88')
                          and mandate.get('review_origin') == 'source_reviewed_agent'
                          and item.get('source_reviewed') is True
                          and item.get('english_summary') == mandate.get('english_summary')
                          and prior['topics'] == ['critical_infrastructure']
                          and all(prior[k] == mandate.get(k) for k in
                                  ('topics','short_rationale','relevance','viewpoints','evidence_quote')))
            # Earlier copy-only review left a broad sector list coded as
            # seven security topics. Retain the checked copy and test the
            # independent AI proposal against its own sentence.
            previous = correction.get('prior_apec_copy') or {}
            apec = (key == ('988bc52e00995f14128a','4169a890ffbe114a7a5c82188f29f9b847a88671213e064232d8b24361273f20')
                    and previous.get('review_origin') == 'source_reviewed_agent'
                    and all(item.get(k) == previous[k] for k in previous.get('review_scope', ()))
                    and previous.get('reviewed_source_text') == body
                    and prior['ai_announcement'] == {'status':'legacy_security_ai','reason':'existing_ai_topic'}
                    and 'artificial_intelligence' in prior['topics'])
            # The full remarks and the news report have separate copy histories.
            # Only the full text explicitly proposes regional data governance.
            leaders_remarks = (key == ('b4287079579f46e5f20c','0b8af8ed2bd105fd2cc4e1bc38b5e384a94dd8d4a3ea6472b0c88bc526ae76d3')
                               and previous.get('review_origin') == 'source_reviewed_agent'
                               and prior['ai_announcement'] == {'status':'legacy_security_ai','reason':'existing_ai_topic'}
                               and item.get('source_reviewed') is True
                               and item.get('ticker_message') == previous.get('ticker_message')
                               and item.get('english_summary') in (previous.get('english_summary'), correction.get('civilian_ai',{}).get('summary')))
            if apec or leaders_remarks:
                from collect_government_news import validate_ai_announcement_output
                try:
                    decision = validate_ai_announcement_output(body, correction['civilian_ai'])
                except (KeyError, TypeError, ValueError, RuntimeError, AttributeError):
                    decision = {}
                expected_quote = (body[body.index('We should build an open ecosystem'):body.index(' Fourth,')]
                                  if leaders_remarks else body[body.index('Emphasizing innovation'):body.index(' Xi stressed')])
                if (decision.get('status') != 'included'
                        or decision['evidence_quote'] != expected_quote
                        or item.get('ai_announcement_source_reviewed_sha256') not in (None,digest)):
                    stale.append(item['id'])
                    continue
                revised.update(related=False, relevance='not_related', topics=[],
                               primary_narrative='none_unclear', secondary_narratives=[],
                               ai_announcement=decision,
                               short_rationale='Xi urged wider AI adoption. His list of areas for regional cooperation included energy and food security without specifying a supply risk, dependency or protective measure.')
                if leaders_remarks:
                    revised['short_rationale'] = ('Xi proposed broader AI use to modernize industry. He called for stable supply chains, secure data flows and cooperation on energy and food security without specifying a threat, dependency or protective measure.')
            elif reassessed:
                # The launch names AI as an opportunity only. Bind that
                # finding to this full text, including the deployed interim
                # state that already dropped the infrastructure label.
                if (prior['ai_announcement'] != {'status':'excluded','reason':'no_ai_in_saved_monitor_record'}
                        or item.get('ai_announcement_source_reviewed_sha256') not in (None,digest)):
                    stale.append(item['id'])
                    continue
                revised.update(related=False, relevance='not_related', topics=[],
                               primary_narrative='none_unclear', secondary_narratives=[],
                               short_rationale='Ding called for better national data services and connectivity. He identified no essential service at risk of disruption or requiring protection.')
            elif (key == ('8dcef13be6d8767c597d','2d3b43a8dc4dde2af67583b76fa4b3293a644690e3b8bace1a0e627c2349327b')
                    and prior['topics'] == ['water','climate_environment','critical_infrastructure','civil_protection']
                    and prior['primary_narrative'] == 'water'):
                revised.update(topics=['water','climate_environment'],secondary_narratives=['climate_environment'],
                    short_rationale='Conservation helped restore Huangqihai Lake after it nearly dried up. Xi urged wetland restoration and biodiversity protection. He separately called for safe, efficient operation and timely construction of computing facilities.')
            elif (key == ('902c930a4fb1772c6dd8','f8ab34b35b03e07209a799f41051933049581f9630209c4b6ecb3697d9d699ae')
                    and prior['topics'] == ['artificial_intelligence','diplomacy_alliances']
                    and prior['ai_announcement'] == {'status':'legacy_security_ai','reason':'existing_ai_topic'}
                    and not prior['roles'] and len(prior['viewpoints']) == 2):
                from government_copy_contract import ai_context_only
                # Preserve the old agent projection only as a migration input.
                decision = dict(correction['civilian_ai'])
                decision.pop('substantive', None)
                decision['status'] = 'included'
                if (decision.get('evidence_quote') != body.split(' -- ',1)[1].split(' Ding,')[0]
                        or not ai_context_only(decision['evidence_quote'])
                        or item.get('ai_announcement_source_reviewed_sha256') not in (None,digest)):
                    stale.append(item['id'])
                    continue
                revised['viewpoints'][0]['evidence_quote'] = decision['evidence_quote']
                revised.update(related=False,relevance='not_related',topics=[],primary_narrative='none_unclear',
                    secondary_narratives=[],ai_announcement=decision,
                    short_rationale='Ding and Wong expressed interest in closer AI cooperation. Their proposals concern bilateral development and exchanges without identifying a security threat or protective action.')
            else:
                stale.append(item['id'])
                continue
            current = {k:item.get(k) for k in fields}
            accepted_inputs = [prior, revised]
            if reassessed:
                accepted_inputs.append(copy.deepcopy(revised))
                revised['ai_announcement'] = {'status':'excluded','reason':'incidental_ai_reference'}
            if key[0] == '902c930a4fb1772c6dd8':
                old_agent = revised
                revised = dict(revised, ai_announcement=dict(status='excluded', reason='passing_sector_or_agenda_list'))
                accepted_inputs.append(revised)
                if current == old_agent and item.get('ai_announcement_source_reviewed_sha256') == digest:
                    accepted_inputs = [old_agent]
                    reassessed = True
            if (current not in accepted_inputs or (item.get('source_reviewed') and not (reassessed or apec or leaders_remarks) and current != revised)
                    or any(not part.get('evidence_quote') or part['evidence_quote'] not in body
                           for part in (revised,*revised['roles'],*revised['viewpoints']))):
                stale.append(item['id'])
                continue
            if leaders_remarks:
                revised['english_summary'] = decision['summary']
            item.update(revised,source_reviewed=True,source_text_sha256=digest)
            if reassessed or key[0] == '902c930a4fb1772c6dd8' or ('civilian_ai' in correction and revised['ai_announcement'].get('status') == 'included'):
                item['ai_announcement_source_reviewed_sha256'] = digest
            applied.append(item['id'])
            continue
        if 'sector_review_followup' in correction:
            prior = dict(correction)
            review = prior.pop('sector_review_followup')
            body = review.get('reviewed_source_text', '')
            digest = '617d5d43ea3f349fb80e069a98ad200779e9fe475fd9e243155316baff04f5d9'
            before = dict(topics=prior['topics'], secondary_narratives=prior['topics'][1:],
                          short_rationale=prior['short_rationale'])
            after = dict(topics=['diplomacy_alliances','technology_supply_chains'],
                         secondary_narratives=['technology_supply_chains'],
                         short_rationale='Xi urged dialogue to preserve regional stability and called for keeping supply chains open. He proposed AI cooperation to support growth without linking it to a security measure.')
            if (item['id'] != '8a3a580f187cb644fc35' or review.get('prior_review') != prior
                    or review.get('review_origin') != 'source_reviewed_agent'
                    or item.get('url') != review.get('source_url')
                    or prior.get('source_evidence_fingerprint') != source_evidence_fingerprint(item)
                    or item.get('classification_status') != 'provisional'
                    or item.get('primary_narrative') != 'diplomacy_alliances'
                    or not item.get('source_reviewed') or not item.get('related')
                    or any(item.get(k) for k in ('human_reviewed','topic_evidence',
                            'model_evaluation_hold','source_revision_pending','withhold_reason'))
                    or not isinstance(body,str) or len(body) != item.get('source_text_chars')
                    or hashlib.sha256(body.encode()).hexdigest() != digest
                    or review.get('reviewed_source_sha256') != digest
                    or item.get('source_text_sha256') not in (None,digest)
                    or {k:item.get(k) for k in before} not in (before,after)):
                stale.append(item['id'])
                continue
            item.update(after, source_text_sha256=digest)
            applied.append(item['id'])
            continue
        if 'sector_excerpt_followup' in correction:
            prior = dict(correction)
            quote = prior.pop('sector_excerpt_followup')
            staged = copy.deepcopy(item)
            accepted, held = apply_confirmed_corrections([staged], [prior], public=public)
            valid = (accepted == [item['id']] and not held
                     and prior.get('ai_broad_list_exclusion') is True
                     and staged.get('ai_announcement') == prior.get('ai_announcement_after')
                     and quote.get('reviewed_source_text') == prior.get('reviewed_source_text')
                     and set(quote.get('quote_edits') or {}) == {'evidence_quote','viewpoints[0].evidence_quote'})
            patch = reviewed_quote_patch(staged, quote) if valid else None
            if (not patch or set(patch) != {'evidence_quote','viewpoints','roles','source_text_sha256'}
                    or any(not part.get('evidence_quote') or part['evidence_quote'] not in quote['reviewed_source_text']
                           for part in (patch, *patch['viewpoints'], *patch['roles']))):
                stale.append(item['id'])
                continue
            staged.update(patch)
            item.clear()
            item.update(staged)
            applied.append(item['id'])
            continue
        if 'topic_excerpt_followup' in correction:
            # Replay the existing decision atomically. Only literal evidence may change.
            prior = dict(correction)
            quote = prior.pop('topic_excerpt_followup')
            staged = copy.deepcopy(item)
            accepted, held = apply_confirmed_corrections([staged], [prior], public=public)
            patch = reviewed_quote_patch(staged, quote, prior_topics=prior.get("topics"))
            if (held or accepted != [item["id"]] or not patch or not item.get("source_reviewed")
                    or not set(patch) <= {"roles", "viewpoints", "evidence_quote", "source_text_sha256"}
                    or any(staged.get(k) != item.get(k) for k in
                           ("topics", "ai_announcement", "short_rationale", "ticker_message"))):
                stale.append(item["id"])
                continue
            item.update(patch)
            applied.append(item["id"])
            continue
        if 'literal_excerpt_followup' in correction:
            # Replay the existing decision on a copy. Do not let replay hide
            # any intervening changes to the speaker or evidence fields.
            prior = dict(correction)
            quote = prior.pop('literal_excerpt_followup')
            staged = copy.deepcopy(item)
            patch = reviewed_quote_patch(staged, quote, legacy_excerpt=True)
            if (not patch or prior.get('viewpoints') != quote['quote_context']['viewpoints']
                    or any(not part.get('evidence_quote') or
                           part['evidence_quote'] not in quote['reviewed_source_text']
                           for part in (patch, *patch['viewpoints'], *patch['roles']))
                    or prior.get('review_origin') != 'source_reviewed_agent'
                    or item.get('country_code') != 'CN'
                    or not item.get('source_reviewed')):
                stale.append(item['id'])
                continue
            accepted, held = apply_confirmed_corrections([staged], [prior], public=public)
            if held or accepted != [item['id']]:
                stale.append(item['id'])
                continue
            staged.update(patch)
            item.clear()
            item.update(staged)
            applied.append(item['id'])
            continue
        if correction.get('forum_list_review') is True:
            # Supersede one exact machine review, never a later human decision.
            prior = correction.get('prior_agent_review', {})
            source = correction.get('reviewed_source_text', '')
            digest = 'e22c99587e808b1da77bbf1e13d3f23c7587e35fffa918041dd8c50efe2797db'
            before = {k: prior.get(k) for k in ('topics', 'short_rationale', 'english_summary',
                                                 'ticker_message', 'evidence_quote', 'viewpoints')}
            before.update(secondary_narratives=['artificial_intelligence'],
                          ai_announcement={'status': 'legacy_security_ai', 'reason': 'existing_ai_topic'})
            after = correction.get('replacement', {})
            valid = (item['id'] == prior.get('id') == '821f8ce01f76985583ed'
                     and prior.get('review_origin') == correction.get('review_origin') == 'source_reviewed_agent'
                     and item.get('url') == prior.get('source_url') == correction.get('source_url')
                     and source_evidence_fingerprint(item) == prior.get('source_evidence_fingerprint')
                     and item.get('classification_status') == 'provisional' and item.get('source_reviewed')
                     and not any(item.get(k) for k in ('human_reviewed', 'source_revision_pending',
                                 'classification_error', 'withhold_reason', 'model_evaluation_hold',
                                 'topic_evidence', 'ai_topic_evidence_quote'))
                     and not diagnostics_before_projection.get('policy_denial') and not retained_ai_attempt
                     and item.get('primary_narrative') == 'diplomacy_alliances'
                     and item.get('ai_announcement_review_version') == 1
                     and isinstance(source, str) and len(source) == item.get('source_text_chars')
                     and hashlib.sha256(source.encode()).hexdigest() == digest == correction.get('reviewed_source_sha256')
                     and retained_body in (None, source) and item.get('source_text_sha256') in (None, digest)
                     and isinstance(after, dict) and set(before) == set(after)
                     and ({k: item.get(k) for k in before} in (before, after)
                          or _prior_copy_matches(item, before, 'b41dfde7ce18b4d3ebffe80afef400f396867a3e1dec5b7564a33d54acf1b463'))
                     and after['topics'] == ['diplomacy_alliances'] and after['secondary_narratives'] == []
                     and after['ai_announcement'] == {'status': 'excluded', 'reason': 'incidental_ai_reference'}
                     and after['evidence_quote'] in source and 'law enforcement' in after['evidence_quote']
                     and len(after['viewpoints']) == 2
                     and all(v['evidence_quote'] and v['evidence_quote'] in source for v in after['viewpoints'])
                     and 1 <= len(after['english_summary'].split()) <= 45
                     and 1 <= len(after['ticker_message'].split()) <= 18)
            if not valid:
                stale.append(item['id'])
                continue
            item.update(copy.deepcopy(after), source_text_sha256=digest, ai_announcement_source_reviewed_sha256=digest)
            applied.append(item['id'])
            continue
        if correction.get('reviewed_dual_copy_hold') is True:
            # Pin both failures. The AI rejection retains its input but not
            # its generated prose, so validate a fresh editorial decision
            # against the complete original. Never release security labels.
            from collect_government_news import validate_ai_announcement_output
            body = correction.get('reviewed_source_text')
            sha = correction.get('reviewed_source_sha256')
            diag = diagnostics_before_projection
            attempt = retained_ai_attempt
            failure = 'unsupported_generated_copy_artifact'
            prior = {'status':'unverified', 'reason':'ModelOutputError:' + failure}
            try:
                verdict = validate_ai_announcement_output(body, correction['reviewed_ai_announcement'])
            except (KeyError, TypeError, ValueError, RuntimeError, AttributeError):
                verdict = None
            def pinned_hash(value):
                return hashlib.sha256(json.dumps(value, ensure_ascii=False,
                    sort_keys=True, separators=(',', ':')).encode()).hexdigest()
            replay = (verdict and item.get('ai_announcement') == verdict
                      and item.get('ai_announcement_review_version') == 1
                      and item.get('ai_announcement_source_reviewed_sha256') == sha
                      and item.get('english_summary') == verdict.get('summary'))
            pinned = (diag.get('stage') == 'summary'
                      and not diag.get('policy_denial')
                      and diag.get('source_text') == retained_body == attempt.get('source') == body
                      and diag.get('source_sha256') == attempt.get('source_sha256') == sha
                      and attempt.get('status') == 'failed' and attempt.get('error') == failure
                      and attempt.get('error_type') == 'ModelOutputError'
                      and pinned_hash(diag) == correction.get('diagnostics_sha256')
                      and pinned_hash(attempt) == correction.get('attempt_sha256'))
            initial = (item.get('ai_announcement') == prior and not item.get('english_summary')
                       and item.get('ai_announcement_review_version') is None
                       and item.get('ai_announcement_source_reviewed_sha256') is None)
            if (not verdict or verdict.get('status') != 'included'
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or correction.get('source_url') != item.get('url')
                    or correction.get('source_evidence_fingerprint') != source_evidence_fingerprint(item)
                    or not isinstance(body, str) or not 300 <= len(body) <= 75000
                    or hashlib.sha256(body.encode()).hexdigest() != sha
                    or item.get('source_text_sha256') != sha or item.get('source_language') != 'en'
                    or item.get('classification_status') != 'needs_review'
                    or item.get('classification_error') != failure
                    or item.get('human_reviewed') or item.get('source_reviewed')
                    or item.get('source_revision_pending') or item.get('withhold_reason')
                    or item.get('model_evaluation_hold')
                    or not ((pinned and (initial or replay))
                            or (public and replay and not attempt and not diag and retained_body is None))):
                stale.append(item['id'])
                continue
            item.update(english_summary=verdict['summary'], ai_announcement=verdict,
                        ai_announcement_source_reviewed_sha256=sha, ai_announcement_review_version=1)
            applied.append(item['id'])
            continue
        if 'reviewed_ai_rejection' in correction:
            # Resolve only the independent AI verdict. Never erase the failed
            # requests, modify the security taxonomy or certify unrelated copy.
            from collect_government_news import validate_ai_announcement_output
            failure = correction['reviewed_ai_rejection']
            sha = correction.get('reviewed_source_sha256')
            seed = retained_ai_attempt.get('source') or ''
            ai = correction.get('reviewed_ai_announcement') or {}
            expected = {'ai_announcement_headline_lacks_ai': 'included',
                        'ai_announcement_evidence_only_broad_list': 'excluded'}.get(failure)
            try:
                verdict = validate_ai_announcement_output(seed or ai['evidence_quote'], ai)
            except (KeyError, TypeError, ValueError, RuntimeError, AttributeError):
                verdict = None
            prior = {'status':'unverified', 'reason':'ModelOutputError:' + failure}
            replay = (item.get('ai_announcement_source_reviewed_sha256') == sha
                      and item.get('ai_announcement') == verdict)
            pinned = (seed and hashlib.sha256(seed.encode()).hexdigest() == sha
                      and retained_ai_attempt.get('source_sha256') == sha
                      and retained_ai_attempt.get('status') == 'failed'
                      and retained_ai_attempt.get('error_type') == 'ModelOutputError'
                      and retained_ai_attempt.get('error') == failure
                      and retained_ai_attempt.get('validation_note') == failure
                      and retained_ai_attempt.get('request_number') == 2)
            if (not expected or not verdict or verdict.get('status') != expected
                    or not re.fullmatch('[a-f0-9]{64}', sha or '')
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or correction.get('source_url') != item.get('url')
                    or correction.get('source_evidence_fingerprint') != source_evidence_fingerprint(item)
                    or item.get('classification_status') != 'provisional'
                    or item.get('source_text_sha256') not in (None, sha)
                    or item.get('ai_announcement_source_reviewed_sha256') not in (None, sha)
                    or item.get('source_reviewed') or item.get('human_reviewed')
                    or item.get('source_revision_pending') or item.get('withhold_reason')
                    or item.get('model_evaluation_hold') or diagnostics_before_projection.get('policy_denial')
                    or not ((pinned and (replay or item.get('ai_announcement') == prior))
                            or (public and replay and not retained_ai_attempt))):
                stale.append(item['id'])
                continue
            item.update(ai_announcement=verdict, ai_announcement_review_version=1,
                        ai_announcement_source_reviewed_sha256=sha)
            applied.append(item['id'])
            continue
        if correction.get('missing_native_quote_only') is True:
            # Resolve only the independent AI field. Preserve both failed
            # requests and leave the security classification on hold.
            from collect_government_news import validate_ai_announcement_output
            body = retained_body or ''
            sha = correction.get('reviewed_source_sha256')
            failed = 'ai_announcement_missing_quote'
            prior = {'status':'unverified', 'reason':'ModelOutputError:' + failed}
            ai = correction.get('reviewed_ai_announcement') or {}
            try:
                verdict = validate_ai_announcement_output(body or ai['evidence_quote'], ai)
            except (KeyError, TypeError, ValueError, RuntimeError, AttributeError):
                verdict = None
            replay = (item.get('ai_announcement_source_reviewed_sha256') == sha
                      and item.get('ai_announcement') == verdict)
            pin = (body and hashlib.sha256(body.encode()).hexdigest() == sha
                   and retained_ai_attempt.get('source') == body
                   and retained_ai_attempt.get('source_sha256') == sha
                   and retained_ai_attempt.get('status') == 'failed'
                   and retained_ai_attempt.get('error_type') == 'ModelOutputError'
                   and retained_ai_attempt.get('error') == failed
                   and retained_ai_attempt.get('validation_note') == failed
                   and retained_ai_attempt.get('request_number') == 2)
            if (not verdict or verdict.get('status') != 'included'
                    or not re.fullmatch('[a-f0-9]{64}', sha or '')
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or correction.get('source_url') != item.get('url')
                    or correction.get('source_evidence_fingerprint') != source_evidence_fingerprint(item)
                    or correction.get('reviewed_summary') != item.get('english_summary')
                    or correction.get('classification_error') != item.get('classification_error')
                    or item.get('classification_status') != 'needs_review'
                    or item.get('source_text_sha256') not in (None, sha)
                    or item.get('ai_announcement_source_reviewed_sha256') not in (None, sha)
                    or item.get('human_reviewed') or item.get('source_reviewed')
                    or item.get('model_evaluation_hold') or item.get('source_revision_pending')
                    or item.get('withhold_reason') or diagnostics_before_projection.get('policy_denial')
                    or not ((pin and (replay or item.get('ai_announcement') == prior))
                            or (public and replay and not retained_ai_attempt and not body))):
                stale.append(item['id'])
                continue
            item.update(ai_announcement=verdict, ai_announcement_review_version=1,
                        ai_announcement_source_reviewed_sha256=sha)
            applied.append(item['id'])
            continue
        topic_hold = correction.get('held_topic_ai_only') is True
        if correction.get('held_summary_ai_only') is True or topic_hold:
            # A rejected summary supplies no evidence against AI relevance.
            # Bind the independent decision to the exact original and keep
            # every security field and private rejection unchanged.
            from collect_government_news import validate_ai_announcement_output
            body = correction.get('reviewed_source_text')
            sha = correction.get('reviewed_source_sha256')
            diag = diagnostics_before_projection
            ai = correction.get('reviewed_ai_announcement') or {}
            try:
                verdict = validate_ai_announcement_output(body, ai)
            except (KeyError, TypeError, ValueError, RuntimeError, AttributeError):
                verdict = None
            # Invalid topic checks retain the input and accepted summary but
            # have no rejected summary request. Bind both independently.
            if topic_hold:
                evidence_ok = (
                    item.get('classification_error') == 'topic_checks_invalid_topic'
                    and not correction.get('held_summary_ai_only')
                    and not diag
                    and correction.get('source_identity_fingerprint') == source_identity_fingerprint(item)
                    and bool(item.get('english_summary'))
                    and item['english_summary'] == correction.get('reviewed_summary')
                    and ((public and retained_body is None) or retained_body == body))
            else:
                evidence_ok = (
                    item.get('classification_error') == 'unsupported_generated_copy_artifact'
                    and ((public and not diag and retained_body is None) or (
                        diag.get('stage') == 'summary' and diag.get('source_sha256') == sha
                        and diag.get('source_text') == retained_body == body
                        and diag.get('request_sha256')
                        and diag['request_sha256'] == correction.get('rejected_request_sha256'))))
            if (not verdict or verdict.get('status') != 'included'
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or correction.get('source_url') != item.get('url')
                    or correction.get('source_evidence_fingerprint') != source_evidence_fingerprint(item)
                    or not isinstance(body, str) or not 300 <= len(body) <= 75000
                    or hashlib.sha256(body.encode()).hexdigest() != sha
                    or item.get('source_text_sha256') not in (None, sha)
                    or item.get('ai_announcement_source_reviewed_sha256') not in (None, sha)
                    or item.get('classification_status') != 'needs_review'
                    or not evidence_ok
                    or item.get('ai_announcement_review_version') != 1
                    or item.get('ai_announcement') not in (verdict, {
                        'status':'excluded','reason':'no_ai_in_saved_monitor_record'})
                    or item.get('human_reviewed') or item.get('source_reviewed')
                    or item.get('source_revision_pending') or retained_ai_attempt
                    or item.get('model_evaluation_hold') or item.get('withhold_reason')
                    or diag.get('policy_denial') or retained_body not in (None, body)):
                stale.append(item['id'])
                continue
            item.update(ai_announcement=verdict, ai_announcement_source_reviewed_sha256=sha)
            applied.append(item['id'])
            continue
        if 'ai_copy_followup' in correction:
            # One source review can repair a government summary and the
            # mechanically reused AI announcement for the same stable ID.
            # Apply both to a staged record so a stale step publishes neither.
            followup = correction['ai_copy_followup']
            valid = ((correction.get('copy_only') is True
                      or correction.get('source_drift_copy_only') is True)
                     and isinstance(followup, dict)
                     and followup.get('ai_copy_only') is True
                     and 'ai_copy_followup' not in followup
                     and (correction.get('source_text_sha256')
                          or correction.get('reviewed_current_source_sha256'))
                         == followup.get('reviewed_source_sha256')
                     and all(followup.get(key) == correction.get(key) for key in (
                         'id', 'review_origin', 'source_url',
                         'source_evidence_fingerprint', 'reviewed_identity')))
            staged = copy.deepcopy(item)
            if valid:
                original = {key: value for key, value in correction.items()
                            if key != 'ai_copy_followup'}
                for step in (original, followup):
                    accepted, held = apply_confirmed_corrections(
                        [staged], [step], public=public)
                    if held or accepted != [item['id']]:
                        valid = False
                        break
            if valid:
                item.clear()
                item.update(staged)
                applied.append(item['id'])
            else:
                stale.append(item['id'])
            continue
        if 'issue_day_followup' in correction:
            # The prior review binds its original timestamp. Validate it on
            # that identity on every replay, then change only publication.
            prior = dict(correction)
            pin = prior.pop('issue_day_followup')
            body = pin.get('reviewed_source_text')
            sha = pin.get('reviewed_source_sha256')
            try:
                issued = dt.date.fromisoformat(pin['issued'])
            except (TypeError, ValueError, KeyError):
                stale.append(item['id'])
                continue

            def local_day(day):
                instant = dt.datetime.combine(day, dt.time(), ZoneInfo('America/Toronto'))
                return dict(published_date=day.isoformat(),
                            published_at=instant.astimezone(dt.timezone.utc).isoformat())

            before = local_day(issued + dt.timedelta(days=1))
            after = local_day(issued)
            staged = {**copy.deepcopy(item), **before}
            stamp = f'{issued:%B} {issued.day}, {issued.year}'
            heading = str(item.get('title')) + ' From: '
            if not (item.get('country_code') == 'CA' and item.get('publication_precision') == 'day'
                    and item.get('classification_status') == 'provisional'
                    and not any(item.get(k) for k in ('human_reviewed','source_revision_pending',
                                                      'model_evaluation_hold','withhold_reason'))
                    and not diagnostics_before_projection.get('policy_denial')
                    and {k:item.get(k) for k in before} in (before, after)
                    and pin.get('review_scope') == ['published_date','published_at']
                    and pin.get('source_url') == item.get('url')
                    and str(item.get('url')).startswith('https://www.canada.ca/en/')
                    and source_evidence_fingerprint(staged) == pin.get('source_evidence_fingerprint')
                    and source_evidence_fingerprint({**item, **after}) == pin.get('source_evidence_fingerprint_after')
                    and isinstance(body, str) and len(body) == item.get('source_text_chars')
                    and hashlib.sha256(body.encode()).hexdigest() == sha
                    and item.get('source_text_sha256') in (None,sha)
                    and body.startswith((heading + 'Health Canada Media advisory ' + stamp + ', ',
                                         heading + 'Correctional Service Canada News release ' + stamp + ' – '))
                    and apply_confirmed_corrections([staged], [prior], public=public) == ([item['id']], [])):
                stale.append(item['id'])
                continue
            staged.update(after, source_text_sha256=sha)
            item.update(staged)
            applied.append(item['id'])
            continue
        if 'nested_quote_followup' in correction:
            # Preserve the reviewed top-level quote and independently verify
            # the literal first viewpoint against the very same original.
            original = dict(correction)
            quote = original.pop('nested_quote_followup')
            staged = copy.deepcopy(item)
            valid = (isinstance(quote, dict) and quote.get('legacy_viewpoint_quote') is True
                     and _matching_legacy_quote(original, quote)
                     and ('english_summary' not in original
                          or original['english_summary'] == staged.get('english_summary'))
                     and original['review_origin'] == 'source_reviewed_agent'
                     and set(quote.get('quote_edits', {})) == {'viewpoints[0].evidence_quote'}
                     and original['evidence_quote'] == staged.get('evidence_quote')
                     and original['evidence_quote'] in (quote.get('reviewed_source_text') or '')
                     and not item.get('human_reviewed') and not item.get('source_revision_pending')
                     and not diagnostics_before_projection.get('policy_denial')
                     and retained_body in (None, quote.get('reviewed_source_text'))
                     and all(original[k] and original[k] == quote.get(k) for k in
                             ('id', 'review_origin', 'source_url', 'source_evidence_fingerprint')))
            if valid and apply_confirmed_corrections([staged], [original], public=public) == ([item['id']], []):
                patch = reviewed_quote_patch(staged, quote, prior_evidence=original['evidence_quote'])
                if patch is not None and set(patch) == {'roles', 'viewpoints', 'evidence_quote', 'source_text_sha256'}:
                    item.update(viewpoints=patch['viewpoints'], source_text_sha256=patch['source_text_sha256'])
                    applied.append(item['id'])
                    continue
            stale.append(item['id'])
            continue
        if 'role_quote_followup' in correction:
            # Replay the legacy viewpoint first. Only the exact remaining
            # role quotation can change, and both steps must validate.
            original = dict(correction)
            quote = original.pop('role_quote_followup')
            staged = copy.deepcopy(item)
            valid = (isinstance(quote, dict) and quote.get('legacy_role_quote') is True
                     and set(original) == {'id', 'review_origin', 'source_url',
                                           'source_evidence_fingerprint', 'viewpoints'}
                     and original['review_origin'] == 'source_reviewed_agent'
                     and set(quote.get('quote_edits', {})) == {'roles[0].evidence_quote'}
                     and not item.get('human_reviewed') and not item.get('source_revision_pending')
                     and not diagnostics_before_projection.get('policy_denial')
                     and not (item.get('source_reviewed') and item.get('viewpoints') != original['viewpoints'])
                     and all(original[k] and original[k] == quote.get(k) for k in
                             ('id', 'review_origin', 'source_url', 'source_evidence_fingerprint')))
            if (valid and apply_confirmed_corrections([staged], [original], public=public)
                    == ([item['id']], []) and staged.get('viewpoints') == original['viewpoints']):
                patch = reviewed_quote_patch(staged, quote, prior_viewpoints=original['viewpoints'])
                if patch is not None and set(patch) == {'roles', 'viewpoints', 'evidence_quote', 'source_text_sha256'}:
                    staged.update(patch)
                    item.update(staged)
                    applied.append(item['id'])
                    continue
            stale.append(item['id'])
            continue
        if 'literal_quote_followup' in correction:
            original = dict(correction)
            quote = original.pop('literal_quote_followup')
            staged = copy.deepcopy(item)
            valid = (isinstance(quote, dict) and quote.get('literal_evidence_only') is True
                     and 'literal_quote_followup' not in quote
                     and item.get('classification_status') == 'provisional'
                     and not item.get('human_reviewed') and not item.get('source_revision_pending')
                     and not diagnostics_before_projection.get('policy_denial')
                     and all(quote.get(k) == original.get(k) for k in
                             ('id','review_origin','source_url','source_evidence_fingerprint')))
            if valid:
                for step in (original, quote):
                    if apply_confirmed_corrections([staged], [step], public=public) != ([item['id']], []):
                        valid = False
                        break
            if valid:
                item.clear()
                item.update(staged)
                applied.append(item['id'])
            else:
                stale.append(item['id'])
            continue
        if 'ai_broad_list_followup' in correction:
            # Keep an earlier source/copy correction active when a later,
            # independently reviewed AI verdict for the same ID is withdrawn.
            # Apply both to a staged record so a stale step changes nothing.
            followup = correction['ai_broad_list_followup']
            valid = (isinstance(followup,dict)
                     and followup.get('ai_broad_list_exclusion') is True
                     and 'ai_broad_list_followup' not in followup
                     and correction.get('review_origin')=='source_reviewed_agent'
                     and not item.get('human_reviewed')
                     and not item.get('source_revision_pending')
                     and retained_ai_attempt.get('status') not in {'started','failed'}
                     and not (item.get('classification_diagnostics') or {}).get('policy_denial')
                     and all(followup.get(key)==correction.get(key) for key in (
                         'id','review_origin','source_url')))
            staged=copy.deepcopy(item)
            if valid:
                original={k:v for k,v in correction.items()
                          if k!='ai_broad_list_followup'}
                accepted,held=apply_confirmed_corrections([staged],[original],public=public)
                valid=not held and accepted==[item['id']]
                # Older fixture/checkpoint revisions never had an independent
                # AI verdict. Keep their original source review effective;
                # only withdraw the exact later included verdict when present.
                if valid and staged.get('ai_announcement') is not None:
                    verdict = dict(followup)
                    quotes = verdict.pop('topic_review_quotes', None)
                    accepted,held=apply_confirmed_corrections([staged],[verdict],public=public)
                    valid=not held and accepted==[item['id']]
                    if valid and quotes is not None:
                        valid = (isinstance(quotes, dict)
                                 and set(quotes) == {'quote_context', 'quote_edits', 'reviewed_identity'}
                                 and original.get('review_decision') ==
                                 'remove_incidental_artificial_intelligence_topic_after_full_source_review')
                        if valid:
                            patch = reviewed_quote_patch(staged, {**verdict, **quotes},
                                                         prior_topics=original.get('topics'))
                            valid = patch is not None
                            if valid:
                                staged.update(patch)
            if valid:
                item.clear();item.update(staged);applied.append(item['id'])
            else:stale.append(item['id'])
            continue
        if 'source_drift_quote_followup' in correction:
            # Keep the existing source-checked summary repair for this ID and
            # add only a separately pinned quotation repair from the publisher's
            # current full page. Both steps must be valid on one staged record.
            followup = correction['source_drift_quote_followup']
            valid = (isinstance(followup, dict)
                     and followup.get('source_drift_quote_repair') is True
                     and 'source_drift_quote_followup' not in followup
                     and item.get('source_text_sha256') == correction.get('source_text_sha256')
                     and all(followup.get(key) == correction.get(key) for key in (
                         'id', 'review_origin', 'source_url', 'source_text_sha256',
                         'source_evidence_fingerprint')))
            staged = copy.deepcopy(item)
            if valid:
                original = {key:value for key,value in correction.items()
                            if key != 'source_drift_quote_followup'}
                for step in (original, followup):
                    accepted, held = apply_confirmed_corrections([staged], [step], public=public)
                    if held or accepted != [item['id']]:
                        valid = False
                        break
            if valid:
                item.clear(); item.update(staged); applied.append(item['id'])
            else:
                stale.append(item['id'])
            continue
        if 'source_metadata_followup' in correction:
            followup = correction['source_metadata_followup']
            valid = (correction.get('viewpoints_only') is True
                     and isinstance(followup,dict)
                     and followup.get('source_metadata_only') is True
                     and 'source_metadata_followup' not in followup
                     and all(followup.get(key)==correction.get(key) for key in (
                         'id','review_origin','source_url','reviewed_source_sha256',
                         'source_text_sha256','source_evidence_fingerprint','reviewed_identity')))
            staged=copy.deepcopy(item)
            if valid and {'viewpoints','viewpoint_structure'} <= set(followup.get('metadata_after') or {}):
                # This follow-up explicitly covers every field written by its
                # earlier viewpoint-only repair, including an idempotent final state.
                accepted,held=apply_confirmed_corrections([staged],[followup],public=public)
                if not held and accepted==[item['id']]:
                    item.clear();item.update(staged);applied.append(item['id']);continue
            if valid:
                original={k:v for k,v in correction.items() if k!='source_metadata_followup'}
                for step in (original,followup):
                    accepted,held=apply_confirmed_corrections([staged],[step],public=public)
                    if held or accepted!=[item['id']]:valid=False;break
            if valid:
                item.clear();item.update(staged);applied.append(item['id'])
            else:stale.append(item['id'])
            continue
        if 'source_taxonomy_followup' in correction:
            # Compose a later full-source taxonomy review with an earlier
            # quotation-only repair for the same stable ID. Neither step may
            # overwrite a signed review or a held model/source revision.
            followup = correction['source_taxonomy_followup']
            valid = (correction.get('source_metadata_only') is True
                     and isinstance(followup, dict)
                     and followup.get('source_taxonomy_only') is True
                     and 'source_taxonomy_followup' not in followup
                     and all(followup.get(key) == correction.get(key) for key in (
                         'id', 'review_origin', 'source_url', 'reviewed_source_sha256',
                         'source_text_sha256', 'source_evidence_fingerprint',
                         'reviewed_identity', 'reviewed_source_text')))
            staged = copy.deepcopy(item)
            if valid:
                original = {key: value for key, value in correction.items()
                            if key != 'source_taxonomy_followup'}
                for step in (original, followup):
                    accepted, held = apply_confirmed_corrections([staged], [step], public=public)
                    if held or accepted != [item['id']]:
                        valid = False
                        break
            if valid:
                item.clear(); item.update(staged); applied.append(item['id'])
            else:
                stale.append(item['id'])
            continue
        if 'viewpoint_followup' in correction:
            # Explicitly extend a same-source copy review. Preserve legacy
            # replacement semantics for all other historical corrections.
            followup = correction['viewpoint_followup']
            valid = (correction.get('copy_only') is True
                     and isinstance(followup, dict)
                     and followup.get('viewpoints_only') is True
                     and 'viewpoint_followup' not in followup
                     and all(followup.get(key) == correction.get(key) for key in (
                         'id', 'review_origin', 'source_url', 'reviewed_source_sha256',
                         'source_text_sha256', 'source_evidence_fingerprint', 'reviewed_identity')))
            staged = copy.deepcopy(item)
            if valid:
                original = {key:value for key,value in correction.items()
                            if key != 'viewpoint_followup'}
                for step in (original, followup):
                    accepted, held = apply_confirmed_corrections([staged], [step], public=public)
                    if held or accepted != [item['id']]:
                        valid = False
                        break
            if valid:
                item.clear()
                item.update(staged)
                applied.append(item['id'])
            else:
                stale.append(item['id'])
            continue
        # Automated source reviews cannot supersede an owner's signed review.
        if correction.get("review_origin") == "source_reviewed_agent" and item.get("human_reviewed"):
            stale.append(item["id"])
            continue
        if "reviewed_fields_before" in correction and "quote_before" in correction:
            # A combined review must retain the literal source binding even
            # when replayed on the checkpoint preceding the quotation fix.
            body = correction.get("reviewed_source_text")
            quote = correction.get("evidence_quote")
            if not (isinstance(body, str) and len(body) == item.get("source_text_chars")
                    and hashlib.sha256(body.encode()).hexdigest() == correction.get("reviewed_source_sha256")
                    and isinstance(quote, str) and 12 <= len(quote) <= 500 and quote in body
                    and item.get("evidence_quote") in (correction["quote_before"], quote)
                    and not item.get("model_evaluation_hold") and not item.get("withhold_reason")):
                stale.append(item["id"])
                continue
        if "reviewed_fields_before" in correction:
            before = correction["reviewed_fields_before"]
            if (not isinstance(before, dict) or not before
                    or set(before) - {"ticker_message", "short_rationale", "english_summary", "topics"}
                    or not set(before).issubset(correction)
                    or item.get("source_revision_pending") or item.get("human_reviewed")
                    or item.get("classification_status") != "provisional"
                    or correction.get("source_url") != item.get("url")
                    or not ((not item.get("source_reviewed") and
                             all(item.get(k) == v for k, v in before.items()))
                            or (item.get("source_reviewed") and
                                (all(item.get(k) == correction[k] for k in before)
                                     or (item.get("id") == "801167ff8ec160bfb214"
                                         and item.get("source_text_sha256") == correction.get("reviewed_source_sha256")
                                         and _prior_copy_matches(item, before, "32486c099d3ac452465aabbc2f49ab4ea10a33cce7534f79949cae14a4188a60")))))):
                stale.append(item["id"])
                continue
        if "review_preconditions" in correction:
            required = correction["review_preconditions"]
            if (not isinstance(required, dict) or not required
                    or set(required) - {"classification_status", "relevance", "topics"}
                    or any(not isinstance(choices, list) or not choices
                           or item.get(field) not in choices for field, choices in required.items())):
                # A partial source review cannot promote a failed/unclassified
                # record or overwrite a different subsequent classification.
                stale.append(item["id"])
                continue
        reviewed_hash = correction.get("reviewed_source_sha256")
        if (reviewed_hash and item.get('source_revision_pending')
                and item.get('source_revision_sha256')
                and reviewed_hash!=item['source_revision_sha256']
                and correction.get('resolves_source_revision_sha256')!=item['source_revision_sha256']):
            # A cached review of the old body cannot approve or erase evidence
            # for a newly observed revision at the same publisher URL.
            stale.append(item['id'])
            continue
        if (reviewed_hash and item.get("source_text_sha256")
                and item["source_text_sha256"] not in
                    {reviewed_hash, correction.get("source_text_sha256")}):
            stale.append(item["id"])
            continue
        resolved_revision = correction.get("resolves_source_revision_sha256")
        if resolved_revision and (
                not reviewed_hash
                or resolved_revision != correction.get("source_text_sha256")
                or item.get("source_revision_sha256") not in (None, resolved_revision)):
            # A completed review may clear only the exact pending source body.
            # Keep a later publisher revision held, even when its accepted
            # record still carries the older source hash.
            stale.append(item["id"])
            continue
        translation = correction.get("translation_evidence")
        if translation:
            value = translation.get("english_translation", "")
            if (not value or translation.get("source_text_sha256") != correction.get("source_text_sha256")
                    or hashlib.sha256(value.encode()).hexdigest() != translation.get("translation_sha256")
                    or len(value) != correction.get("translated_text_chars")):
                stale.append(item["id"])
                continue
        repaired_translation = None
        repair = correction.get("translation_repair")
        if repair:
            if repair.get("source_text_sha256") != correction.get("source_text_sha256"):
                stale.append(item["id"])
                continue
            if "english_translation" in item:
                repaired_translation = item["english_translation"]
                current_sha = hashlib.sha256(repaired_translation.encode()).hexdigest()
                if current_sha != repair.get("output_sha256"):
                    if current_sha != repair.get("input_sha256"):
                        stale.append(item["id"])
                        continue
                    for replacement in repair.get("replacements", []):
                        old, new = replacement["before"], replacement["after"]
                        if repaired_translation.count(old) != 1:
                            break
                        repaired_translation = repaired_translation.replace(old, new)
                if (hashlib.sha256(repaired_translation.encode()).hexdigest() != repair.get("output_sha256")
                        or len(repaired_translation) != correction.get("translated_text_chars")):
                    stale.append(item["id"])
                    continue
        resolved_error = correction.get("resolves_classification_error")
        if resolved_error and item.get("classification_error") not in (None, resolved_error):
            stale.append(item["id"])
            continue
        fingerprint = correction.get("source_fingerprint")
        if fingerprint and fingerprint not in citation_fingerprints(item,source_fingerprint):
            stale.append(item["id"])
            continue
        evidence_fingerprint = correction.get("source_evidence_fingerprint")
        allowed_evidence = {evidence_fingerprint, correction.get("source_evidence_fingerprint_after"),
                            correction.get("source_evidence_fingerprint_alias")}
        repaired_full_source = (correction.get("source_identity_fingerprint") and
            correction["source_identity_fingerprint"] == source_identity_fingerprint(item) and
            correction.get("full_source_url") == item.get("full_source_url") and
            bool(item.get("source_text_sha256")))
        if evidence_fingerprint and not citation_fingerprints(item,source_evidence_fingerprint)&allowed_evidence and not repaired_full_source:
            stale.append(item["id"])
            continue
        if correction.get('data_context_only') is True:
            # The AI attempt hashes the complete translation. Keep that pin
            # distinct from the independently read original Icelandic article.
            from government_copy_contract import data_prerequisite_only
            before = correction['before']
            quote = before['evidence_quote']
            after = dict(english_summary=correction['english_summary'],
                         ticker_message=correction['ticker_message'],
                         short_rationale=correction['short_rationale'],
                         evidence_quote=item['viewpoints'][0]['evidence_quote']
                         if item.get('viewpoints') else None,
                         topics=[], ai_topic_evidence_quote=None,
                         ai_announcement={'status':'excluded','reason':'incidental_ai_reference'})
            replay = (item.get('source_reviewed') and item.get('source_text_sha256') == reviewed_hash
                      and all(item.get(k) == v for k, v in after.items()))
            valid = (item['id'] == '92357235f7e8f59d4cc9'
                     and item.get('country_code') == 'IS'
                     and item.get('url') == correction.get('source_url')
                     and evidence_fingerprint == source_evidence_fingerprint(item)
                     and reviewed_hash == '76b33860724f5864b4d55269be75a6d273905480eaf4c1426e9da63fdf0b6a44'
                     and correction.get('review_origin') == 'source_reviewed_agent'
                     and not any(item.get(k) for k in ('human_reviewed','source_revision_pending',
                         'classification_error','model_evaluation_hold','withhold_reason','roles'))
                     and not diagnostics_before_projection.get('policy_denial')
                     and item.get('classification_status') == 'provisional'
                     and (not retained_body or hashlib.sha256(retained_body.encode()).hexdigest() == reviewed_hash)
                     and ((public and not retained_ai_attempt) or
                          (retained_ai_attempt.get('status') == 'completed'
                           and retained_ai_attempt.get('source_sha256') == correction['translation_sha256']))
                     and data_prerequisite_only(quote) and before['topics'] == ['artificial_intelligence']
                     and before['ai_announcement'].get('evidence_quote') == quote
                     and after['evidence_quote'] == 'The Data Council will bring ministries and agencies together to coordinate work on data.'
                     and (replay or (not item.get('source_reviewed')
                          and all(item.get(k) == v for k, v in before.items()))))
            if not valid:
                stale.append(item['id'])
                continue
            item.update(after, related=False, relevance='not_related', source_reviewed=True,
                        primary_narrative='none_unclear', secondary_narratives=[],
                        source_text_sha256=reviewed_hash)
            item.pop('ai_topic_evidence_quote', None)
            item.pop('recovered_topic_evidence', None)
            applied.append(item['id'])
            continue
        if correction.get('administration_terms_only') is True:
            native = correction.get('reviewed_source_text') or ''
            before = correction.get('copy_before') or {}
            after = administration_terms(item.get('country_code'), native, before)
            if (correction.get('review_origin') != 'source_reviewed_agent'
                    or item.get('classification_status') != 'provisional'
                    or item.get('source_reviewed') or item.get('source_revision_pending')
                    or item.get('classification_error') or item.get('withhold_reason')
                    or item.get('model_evaluation_hold') or item.get('classification_diagnostics')
                    or item.get('url') != correction.get('source_url')
                    or not evidence_fingerprint or reviewed_hash != hashlib.sha256(native.encode()).hexdigest()
                    or len(native) != item.get('source_text_chars') or retained_body not in (None, native)
                    or set(before) != {'english_summary','ticker_message','viewpoints'}
                    or after == before or {k:item.get(k) for k in before} not in (before,after)):
                stale.append(item['id'])
                continue
            item.update(after)
            item['source_text_sha256'] = reviewed_hash
            applied.append(item['id'])
            continue
        if "rejected_single_topic" in correction:
            before = correction["rejected_single_topic"]
            after = correction.get("short_rationale")
            replay = (item.get("source_reviewed") and item.get("topics") == []
                      and item.get("short_rationale") == after)
            if (not replay and (item.get("source_reviewed")
                    or item.get("topics") != [before["topic"]]
                    or item.get("short_rationale") != before["rationale"])
                    or item.get("roles") or item.get("source_revision_pending")
                    or item.get("classification_status") != "provisional"
                    or item.get("url") != correction.get("source_url")
                    or not evidence_fingerprint or not reviewed_hash
                    or correction.get("review_origin") != "source_reviewed_agent"
                    or correction.get("topics") != [] or correction.get("relevance") != "not_related"
                    or item.get("evidence_quote") != before["quote"]):
                stale.append(item["id"])
                continue
        if correction.get('source_drift_quote_repair') is True:
            # A publisher may revise an English page after an older checkpoint
            # discarded its text. Correct literal quotations from the current
            # official page without treating that revision as a new topic or AI
            # judgment. Pin both the old record and the independently read page.
            allowed = {'id', 'review_origin', 'reviewed_at', 'source_url',
                       'source_text_sha256', 'reviewed_source_sha256',
                       'reviewed_source_text', 'source_evidence_fingerprint',
                       'source_evidence_fingerprint_after', 'reviewed_identity',
                       'source_drift_quote_repair', 'metadata_before',
                       'metadata_after', 'review_note', 'review_scope'}
            before, after = correction.get('metadata_before'), correction.get('metadata_after')
            source = correction.get('reviewed_source_text')
            fields = {'evidence_quote', 'roles', 'viewpoints'}
            valid = (not set(correction) - allowed
                     and correction.get('review_origin') == 'source_reviewed_agent'
                     and correction.get('source_url') == item.get('url')
                     and item.get('classification_status') == 'provisional'
                     and not item.get('source_revision_pending')
                     and not item.get('source_revision_sha256')
                     and item.get('source_text_sha256') == correction.get('source_text_sha256')
                     and reviewed_hash != item.get('source_text_sha256')
                     and correction.get('reviewed_identity') == {
                         key:item.get(key) for key in SOURCE_EVIDENCE_FIELDS}
                     and isinstance(source, str) and 300 <= len(source) <= 75_000
                     and hashlib.sha256(source.encode()).hexdigest() == reviewed_hash
                     and isinstance(before, dict) and isinstance(after, dict)
                     and bool(after) and set(before) == set(after)
                     and set(after) <= fields
                     and set(correction.get('review_scope') or []) == set(after)
                     and all(item.get(key) in (before[key], after[key]) for key in after))
            if valid:
                for field in ('roles', 'viewpoints'):
                    if field not in after:
                        continue
                    old_rows, new_rows = before[field], after[field]
                    valid = (isinstance(old_rows, list) and isinstance(new_rows, list)
                             and len(old_rows) == len(new_rows)
                             and all(isinstance(old, dict) and isinstance(new, dict)
                                     and set(old) == set(new)
                                     and {key:value for key,value in old.items() if key != 'evidence_quote'}
                                         == {key:value for key,value in new.items() if key != 'evidence_quote'}
                                     for old, new in zip(old_rows, new_rows)))
                    if not valid:
                        break
            if valid:
                from collect_government_news import source_contains_quotes
                valid = source_contains_quotes(source, after)
            if not valid:
                stale.append(item['id'])
                continue
            for key, value in after.items():
                item[key] = copy.deepcopy(value)
            applied.append(item['id'])
            continue
        if "source_metadata_only" in correction:
            # Repair inspected legacy quotations/attribution without certifying
            # topics, AI eligibility, translations or an owner's signed review.
            allowed = {'id', 'review_origin', 'reviewed_at', 'source_url',
                       'reviewed_source_sha256', 'source_text_sha256',
                       'source_evidence_fingerprint', 'reviewed_identity',
                       'reviewed_source_text', 'review_note', 'review_scope',
                       'source_metadata_only', 'metadata_before', 'metadata_after'}
            before, after = correction.get('metadata_before'), correction.get('metadata_after')
            source = correction.get('reviewed_source_text')
            fields = {'evidence_quote', 'viewpoints', 'viewpoint_structure',
                      'roles', 'english_summary', 'ticker_message'}
            valid = (correction['source_metadata_only'] is True
                     and correction.get('review_origin') == 'source_reviewed_agent'
                     and item.get('classification_status') == 'provisional'
                     and not item.get('source_revision_pending')
                     and not item.get('source_revision_sha256')
                     and not set(correction) - allowed
                     and bool(evidence_fingerprint) and bool(reviewed_hash)
                     and reviewed_hash == correction.get('source_text_sha256')
                     and correction.get('reviewed_identity') == {
                         key:item.get(key) for key in SOURCE_EVIDENCE_FIELDS}
                     and isinstance(source, str) and 40 <= len(source) <= 75_000
                     and hashlib.sha256(source.encode()).hexdigest() == reviewed_hash
                     and isinstance(before, dict) and isinstance(after, dict)
                     and bool(after) and set(before) == set(after)
                     and set(after) <= fields
                     and set(correction.get('review_scope') or []) == set(after)
                     and all(item.get(key) in (before[key], after[key]) for key in after))
            if valid:
                from collect_government_news import source_contains_quotes, viewpoint_structure_issues
                for field in ('english_summary', 'ticker_message'):
                    if field in after:
                        valid = valid and isinstance(after[field], str) and 1 <= len(after[field].split()) <= (45 if field == 'english_summary' else 18)
                if valid:
                    from government_copy_contract import copy_fact_issues, unsupported_copy_artifacts
                    copy_fields={k:v for k,v in after.items() if k in {'english_summary','ticker_message'}}
                    valid = not copy_fact_issues(source,copy_fields) and not unsupported_copy_artifacts(source,copy_fields)
                quoted = {k:v for k,v in after.items() if k in {'evidence_quote','roles','viewpoints'}}
                valid = valid and isinstance(quoted.get('evidence_quote',''),str)
                for field in ('roles','viewpoints'):
                    if field in quoted:
                        valid = (valid and isinstance(quoted[field],list)
                                 and all(isinstance(row,dict) and isinstance(row.get('evidence_quote',''),str)
                                         for row in quoted[field]))
                valid = valid and source_contains_quotes(source, quoted)
                if 'evidence_quote' in quoted:
                    valid = valid and 20 <= len(quoted['evidence_quote']) <= 500 and len(quoted['evidence_quote'].split()) <= 25
                if 'viewpoints' in after or 'viewpoint_structure' in after:
                    valid = valid and {'viewpoints','viewpoint_structure'} <= set(after)
                    valid = valid and after['viewpoint_structure'] == 'single_viewpoint'
                    valid = valid and before['viewpoint_structure'] in {'single_viewpoint','multiple_viewpoints'}
                    valid = valid and isinstance(before['viewpoints'], list) and len(before['viewpoints']) <= 1
                    valid = valid and isinstance(after['viewpoints'], list) and len(after['viewpoints']) == 1
                    valid = valid and not viewpoint_structure_issues(after)
                    if valid:
                        row=after['viewpoints'][0]
                        valid = (isinstance(row, dict) and set(row) == {
                            'speaker','summary','target','speaker_sentiment','evidence_quote'}
                            and all(isinstance(v,str) and v.strip() for v in row.values())
                            and row['speaker_sentiment'] in {'positive','negative','mixed','neutral','unclear'}
                            and 20 <= len(row['evidence_quote']) <= 500
                            and len(row['evidence_quote'].split()) <= 25)
                if 'roles' in after:
                    # Permit inspected removals or literal quotation repairs,
                    # never new actors, role assignments or rationales.
                    valid = valid and isinstance(before['roles'],list) and isinstance(after['roles'],list)
                    if valid:
                        from collect_government_news import ROLE_ENTITY_CODES
                        remaining=list(before['roles'])
                        for row in after['roles']:
                            match=next((i for i,old in enumerate(remaining)
                                        if {k:v for k,v in old.items() if k not in {'evidence_quote','entity_code'}} ==
                                           {k:v for k,v in row.items() if k not in {'evidence_quote','entity_code'}}
                                        and (row.get('entity_code')==old.get('entity_code') or
                                             (old.get('entity_code') not in ROLE_ENTITY_CODES
                                              and row.get('entity_code')=='OTHER'))),None)
                            if match is None: valid=False;break
                            remaining.pop(match)
            if not valid:
                stale.append(item['id'])
                continue
            item.update(copy.deepcopy(after))
            item['source_text_sha256'] = reviewed_hash
            applied.append(item['id'])
            continue
        if "source_taxonomy_only" in correction:
            # Remove source-disproved security labels while retaining a
            # separately qualified civilian AI announcement for Brief.
            allowed = {'id', 'review_origin', 'reviewed_at', 'source_url',
                       'reviewed_source_sha256', 'source_text_sha256',
                       'source_evidence_fingerprint', 'reviewed_identity',
                       'reviewed_source_text', 'review_note', 'review_scope',
                       'source_taxonomy_only', 'topics_before', 'topics',
                       'short_rationale_before', 'short_rationale',
                       'ticker_message_before', 'ticker_message',
                       'ai_announcement_before', 'reviewed_ai_announcement'}
            source = correction.get('reviewed_source_text')
            before = correction.get('topics_before')
            after = correction.get('topics')
            ai_before = correction.get('ai_announcement_before')
            valid = (correction['source_taxonomy_only'] is True
                     and correction.get('review_origin') == 'source_reviewed_agent'
                     and item.get('classification_status') == 'provisional'
                     and not item.get('human_reviewed')
                     and not item.get('source_revision_pending')
                     and not item.get('source_revision_sha256')
                     and retained_ai_attempt.get('status') not in {'started', 'failed'}
                     and not (item.get('classification_diagnostics') or {}).get('policy_denial')
                     and not set(correction) - allowed
                     and correction.get('review_scope') == [
                         'topics', 'short_rationale', 'ticker_message', 'ai_announcement']
                     and correction.get('source_url') == item.get('url')
                     and correction.get('reviewed_identity') == {
                         key: item.get(key) for key in SOURCE_EVIDENCE_FIELDS}
                     and bool(evidence_fingerprint) and bool(reviewed_hash)
                     and reviewed_hash == correction.get('source_text_sha256')
                     and isinstance(source, str) and 300 <= len(source) <= 75_000
                     and hashlib.sha256(source.encode()).hexdigest() == reviewed_hash
                     and isinstance(before, list) and isinstance(after, list)
                     and bool(after) and len(after) == len(set(after))
                     and set(after) < set(before)
                     and [topic for topic in before if topic in after] == after
                     and 'artificial_intelligence' in before
                     and 'artificial_intelligence' not in after
                     and item.get('topics') in (before, after)
                     and ai_before == {'status': 'legacy_security_ai',
                                       'reason': 'existing_ai_topic'}
                     and all(isinstance(correction.get(field), str)
                             and 1 <= len(correction[field].split()) <= limit
                             and item.get(field) in (correction[field + '_before'],
                                                     correction[field])
                             for field, limit in (('short_rationale', 100),
                                                  ('ticker_message', 18))))
            ai_decision = None
            if valid:
                try:
                    from collect_government_news import validate_ai_announcement_output
                    ai_decision = validate_ai_announcement_output(
                        source, correction['reviewed_ai_announcement'])
                except (KeyError, TypeError, ValueError, RuntimeError):
                    valid = False
                else:
                    valid = (ai_decision.get('status') == 'included'
                             and item.get('ai_announcement') in (ai_before, ai_decision))
            if not valid:
                stale.append(item['id'])
                continue
            item['topics'] = list(after)
            item['primary_narrative'] = after[0]
            item['secondary_narratives'] = after[1:]
            item['short_rationale'] = correction['short_rationale']
            item['ticker_message'] = correction['ticker_message']
            item['ai_announcement'] = ai_decision
            item['ai_announcement_review_version'] = 1
            item['ai_announcement_source_reviewed_sha256'] = reviewed_hash
            item['source_text_sha256'] = reviewed_hash
            item['source_reviewed'] = True
            applied.append(item['id'])
            continue
        if "source_fields_only" in correction:
            # Exact-source identity/evidence repair; never recertify the rest
            # of the classification or replace private failed model inputs.
            allowed = {"id", "review_origin", "reviewed_at", "source_url",
                       "reviewed_source_sha256", "source_text_sha256",
                       "source_evidence_fingerprint", "review_note", "review_scope",
                       "reviewed_identity", "reviewed_source_text", "source_fields_only",
                       "roles_before", "roles", "viewpoints_before", "viewpoints",
                       "native_actor_name"}
            scope = correction.get("review_scope")
            source = correction.get("reviewed_source_text")
            valid = (correction["source_fields_only"] is True
                     and correction.get("review_origin") == "source_reviewed_agent"
                     and item.get("classification_status") == "provisional"
                     and not set(correction) - allowed
                     and scope in (["roles"], ["viewpoints"])
                     and bool(evidence_fingerprint) and bool(reviewed_hash)
                     and reviewed_hash == correction.get("source_text_sha256")
                     and isinstance(source, str) and 300 <= len(source) <= 75_000
                     and hashlib.sha256(source.encode()).hexdigest() == reviewed_hash)
            if valid:
                field = scope[0]
                before, after = correction.get(field + "_before"), correction.get(field)
                valid = (isinstance(before, list) and bool(before) and isinstance(after, list)
                         and len(before) == len(after) and item.get(field) in (before, after)
                         and all(isinstance(row, dict) for row in before + after))
                other = {"viewpoints", "viewpoints_before"} if field == "roles" else {
                    "roles", "roles_before", "native_actor_name"}
                valid = valid and not bool(other & set(correction))
            if valid:
                changed = [(old, new) for old, new in zip(before, after) if old != new]
                valid = len(changed) == 1
            if valid:
                old, new = changed[0]
                key = "entity_code" if field == "roles" else "evidence_quote"
                valid = (set(old) == set(new) and key in old
                         and all(old[name] == new[name] for name in old if name != key))
                if valid and field == "roles":
                    from collect_government_news import ROLE_COUNTRY_NAMES
                    entity = " ".join(str(old.get("entity") or "").casefold().split())
                    native = correction.get("native_actor_name")
                    valid = (bool(ROLE_COUNTRY_NAMES.get(entity))
                             and new[key] == ROLE_COUNTRY_NAMES[entity]
                             and isinstance(native, str) and len(native) >= 3
                             and native in source)
                elif valid:
                    quote = new[key]
                    valid = isinstance(quote, str) and 20 <= len(quote) <= 2000 and quote in source
            if not valid:
                stale.append(item["id"])
                continue
            item[field] = after
            item["source_text_sha256"] = reviewed_hash
            applied.append(item["id"])
            continue
        if "roles_only" in correction:
            # A source-proven role removal cannot certify or rewrite the rest
            # of the classification, copy, AI verdict or retained model input.
            allowed = {"id", "review_origin", "reviewed_at", "source_url",
                       "reviewed_source_sha256", "source_text_sha256",
                       "source_evidence_fingerprint", "review_note", "review_scope",
                       "reviewed_identity", "reviewed_source_text", "roles_only",
                       "roles_before", "remove_role_indexes", "roles"}
            before = correction.get("roles_before")
            after = correction.get("roles")
            indexes = correction.get("remove_role_indexes")
            source = correction.get("reviewed_source_text")
            valid = (correction["roles_only"] is True
                     and correction.get("review_origin") == "source_reviewed_agent"
                     and item.get("classification_status") == "provisional"
                     and not set(correction) - allowed
                     and correction.get("review_scope") == ["roles"]
                     and isinstance(before, list) and bool(before)
                     and isinstance(after, list) and isinstance(indexes, list) and bool(indexes)
                     and all(type(index) is int and 0 <= index < len(before) for index in indexes)
                     and len(indexes) == len(set(indexes))
                     and after == [role for index, role in enumerate(before) if index not in indexes]
                     and item.get("roles") in (before, after)
                     and reviewed_hash == correction.get("source_text_sha256")
                     and bool(evidence_fingerprint)
                     and isinstance(source, str) and 300 <= len(source) <= 75_000
                     and hashlib.sha256(source.encode()).hexdigest() == reviewed_hash)
            if valid:
                from collect_government_news import source_contains_quotes
                valid = source_contains_quotes(source, {"roles": after})
            if not valid:
                stale.append(item["id"])
                continue
            item["roles"] = after
            item["source_text_sha256"] = reviewed_hash
            item["roles_source_reviewed_sha256"] = reviewed_hash
            applied.append(item["id"])
            continue
        if "viewpoints_only" in correction:
            # Restore one source-backed shared position without rewriting
            # topics, roles, copy, qualification or private model provenance.
            allowed = {'id', 'review_origin', 'reviewed_at', 'source_url',
                       'reviewed_source_sha256', 'source_text_sha256',
                       'source_evidence_fingerprint', 'review_note', 'review_scope',
                       'reviewed_identity', 'reviewed_quote_sha256', 'viewpoints_only',
                       'viewpoints_before', 'viewpoint_structure_before',
                       'viewpoints', 'viewpoint_structure'}
            before, after = correction.get('viewpoints_before'), correction.get('viewpoints')
            old_structure = correction.get('viewpoint_structure_before')
            scope = (['viewpoints'] if old_structure == 'single_viewpoint'
                     else ['viewpoint_structure', 'viewpoints'])
            valid = (correction['viewpoints_only'] is True
                     and correction.get('review_origin') == 'source_reviewed_agent'
                     and item.get('classification_status') == 'provisional'
                     and not set(correction) - allowed and bool(evidence_fingerprint)
                     and correction.get('reviewed_identity') == {
                         key: item.get(key) for key in SOURCE_EVIDENCE_FIELDS}
                     and not item.get('source_revision_pending') and not item.get('source_revision_sha256')
                     and isinstance(reviewed_hash, str) and len(reviewed_hash) == 64
                     and all(char in '0123456789abcdef' for char in reviewed_hash)
                     and reviewed_hash == correction.get('source_text_sha256')
                     and before == [] and isinstance(after, list) and len(after) == 1
                     and isinstance(old_structure, str) and old_structure in {'single_viewpoint', 'unclear'}
                     and correction.get('viewpoint_structure') == 'single_viewpoint'
                     and item.get('viewpoint_structure') in {old_structure, 'single_viewpoint'}
                     and item.get('viewpoints') in (before, after)
                     and correction.get('review_scope') == scope)
            if valid:
                row = after[0]
                valid = (isinstance(row, dict) and set(row) == {
                    'speaker', 'summary', 'target', 'speaker_sentiment', 'evidence_quote'}
                    and all(isinstance(value, str) and value.strip() for value in row.values())
                    and row['speaker_sentiment'] in {'positive', 'negative', 'mixed', 'neutral', 'unclear'}
                    and 20 <= len(row['evidence_quote']) <= 500
                    and len(row['evidence_quote'].split()) <= 25
                    and hashlib.sha256(row['evidence_quote'].encode()).hexdigest()
                        == correction.get('reviewed_quote_sha256'))
            if not valid:
                stale.append(item['id'])
                continue
            item['viewpoints'] = after
            item['viewpoint_structure'] = 'single_viewpoint'
            item['source_text_sha256'] = reviewed_hash
            applied.append(item['id'])
            continue
        summary_repair = correction.get('rejected_english_summary_only') is True
        checkpoint_repair = correction.get('reviewed_confirmation_copy') is True
        confirmation_repair = checkpoint_repair or correction.get('rejected_confirmation_ticker_only') is True
        population_repair = correction.get('reviewed_population_summary') is True
        if population_repair or summary_repair or confirmation_repair or correction.get('rejected_topic_copy_only') is True:
            # Only replace reviewed copy. Keep the failed classification and evidence.
            allowed = {'id', 'review_origin', 'reviewed_at', 'source_url',
                       'source_evidence_fingerprint', 'reviewed_identity',
                       'reviewed_native_sha256', 'reviewed_translation_sha256',
                       'rejected_request_sha256', 'rejected_response_sha256',
                       'review_note', 'review_scope', 'copy_before', 'english_summary'}
            if population_repair:
                allowed.add('reviewed_population_summary')
                expected_fields = {'english_summary'}
            elif summary_repair:
                allowed.update({'rejected_english_summary_only', 'reviewed_diagnostic_change'})
                expected_fields = {'english_summary'}
            else:
                if checkpoint_repair:
                    allowed.add('reviewed_confirmation_copy')
                else:
                    allowed.add('rejected_confirmation_ticker_only' if confirmation_repair else 'rejected_topic_copy_only')
                allowed.add('ticker_message')
                expected_fields = {'english_summary', 'ticker_message'}
            diagnostics = item.get('classification_diagnostics') or {}
            native = item.get('text')
            translation = item.get('english_translation')
            before = correction.get('copy_before') or {}
            fields = set(before)
            rejected = diagnostics.get('rejected_output')
            rejected_sha = (hashlib.sha256(json.dumps(rejected, ensure_ascii=False,
                sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                if isinstance(rejected, dict) else None)
            expected_stage = 'summary' if summary_repair else 'topic_review'
            if population_repair:
                from government_copy_contract import extinction_scope_issues, copy_fact_issues
                expected_stage = 'classification'
                request = diagnostics.get('request')
                try:
                    msg = request['input'][-1]
                    passages = json.loads(msg['content'])['source_passages']
                    original = ' '.join(passages.values())
                except (KeyError, TypeError, IndexError, AttributeError, ValueError):
                    stale.append(item['id'])
                    continue
                request_sha = hashlib.sha256(json.dumps(request, ensure_ascii=False,
                    sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                if (msg.get('role') != 'user' or item.get('source_language') != 'en'
                        or item.get('source_reviewed') or item.get('model_evaluation_hold')
                        or item.get('withhold_reason') or request_sha != diagnostics.get('request_sha256')
                        or original != native or native != translation or diagnostics.get('source_text') != native
                        or not isinstance(before.get('english_summary'), str)
                        or not isinstance(correction.get('english_summary'), str)
                        or not extinction_scope_issues(native, before)
                        or copy_fact_issues(native, {'english_summary': correction['english_summary']})):
                    stale.append(item['id'])
                    continue
            if confirmation_repair:
                # The confirmation request carries the full source, not numbered passages.
                # Never adopt the rejected topics or replace a reviewed ticker.
                expected_stage = 'topic_confirmation'
                request = diagnostics.get('request')
                try:
                    message = request['input'][-1]
                    payload = json.loads(message['content'])
                except (KeyError, IndexError, TypeError, ValueError):
                    stale.append(item['id'])
                    continue
                request_sha = hashlib.sha256(json.dumps(request, ensure_ascii=False,
                    sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                from government_copy_contract import unsupported_copy_artifacts
                if (message.get('role') != 'user' or not isinstance(payload, dict)
                        or payload.get('full_official_source') != native
                        or not isinstance(payload.get('proposed_evidence'), dict)
                        or request_sha != diagnostics.get('request_sha256')
                        or diagnostics.get('source_text') != native or native != translation
                        or item.get('source_language') != 'en' or item.get('source_reviewed')
                        or item.get('model_evaluation_hold') or item.get('withhold_reason')
                        or before.get('ticker_message') is not None
                        or (not checkpoint_repair and (before.get('english_summary') != item.get('english_summary')
                            or correction.get('english_summary') != item.get('english_summary')))
                        or not isinstance(native, str) or not isinstance(rejected, dict)
                        or not isinstance(rejected.get('confirmed_topics'), list)
                        or not rejected['confirmed_topics']
                        or any(not isinstance(code, str) or code not in payload['proposed_evidence']
                               for code in rejected['confirmed_topics'])
                        or not unsupported_copy_artifacts(native, {'ticker_message': rejected.get('ticker_message')})):
                    stale.append(item['id'])
                    continue
                if checkpoint_repair:
                    # Only repair a demonstrably defective cached summary on the
                    # same source. Keep that checkpoint and the failed review.
                    from government_copy_contract import copy_fact_issues
                    key = hashlib.sha256(('publisher-english-summary-v1\n' + native).encode()).hexdigest()
                    checkpoint = (item.get('translation_checkpoint') or {}).get(key)
                    original = {'short_english_summary': before.get('english_summary')}
                    replacement = {'english_summary': correction.get('english_summary')}
                    if (checkpoint != original or not isinstance(original['short_english_summary'], str)
                            or not (unsupported_copy_artifacts(native, original)
                                    or copy_fact_issues(native, original))
                            or copy_fact_issues(native, replacement)):
                        stale.append(item['id'])
                        continue
            if summary_repair:
                request = diagnostics.get('request')
                request_sha = hashlib.sha256(json.dumps(request, ensure_ascii=False,
                    sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                # Earlier Armenian records had an English-only publisher route
                # but no language field. Require the exact retained user input.
                legacy_english = (armenian_english_release(item) and isinstance(request, dict)
                                  and isinstance(request.get("input"), list)
                                  and any(isinstance(m, dict) and m.get("role") == "user"
                                          and m.get("content") == native for m in request["input"]))
                if ((item.get('source_language') != 'en' and not legacy_english) or native != translation
                        or item.get('source_reviewed') or item.get('model_evaluation_hold')
                        or item.get('withhold_reason') or before != {'english_summary': None}
                        or diagnostics.get('source_text') != native
                        or not isinstance(request, dict) or request_sha != diagnostics.get('request_sha256')
                        or not isinstance(rejected, dict)
                        or not isinstance(rejected.get('short_english_summary'), str)):
                    stale.append(item['id'])
                    continue
                from government_copy_contract import unsupported_copy_artifacts, reviewed_chain_diagnostic
                issues = diagnostics.get('copy_issues')
                over_limit = (issues == [{'field':'short_english_summary', 'artifact':'summary_exceeds_45_words'}]
                              and len(rejected['short_english_summary'].split()) > 45)
                # A malformed sentence can trigger several copy checks. Require
                # every saved diagnostic to reproduce against this exact original.
                malformed = (isinstance(issues, list) and bool(issues)
                             and set(rejected) == {'short_english_summary'}
                             and isinstance(native, str)
                             and isinstance(request.get('input'), list)
                             and any(isinstance(msg, dict) and msg.get('role') == 'user'
                                     and isinstance(msg.get('content'), str)
                                     and native in msg['content']
                                     for msg in request['input'])
                             and (_reviewed_diagnostics_match(correction, diagnostics,
                                     unsupported_copy_artifacts(native, rejected))
                                  or ('reviewed_diagnostic_change' not in correction
                                      and reviewed_chain_diagnostic(native, rejected, issues))))
                if not ((over_limit and 'reviewed_diagnostic_change' not in correction) or malformed):
                    stale.append(item['id'])
                    continue
            if (set(correction) - allowed
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or item.get('classification_status') != 'needs_review'
                    or item.get('classification_error') != 'unsupported_generated_copy_artifact'
                    or item.get('human_reviewed') or item.get('source_revision_pending')
                    or diagnostics.get('stage') != expected_stage
                    or diagnostics.get('policy_denial')
                    or not evidence_fingerprint
                    or correction.get('reviewed_identity') != {
                        key: item.get(key) for key in SOURCE_EVIDENCE_FIELDS}
                    or correction.get('source_url') != item.get('url')
                    or not isinstance(native, str) or not 300 <= len(native) <= 75_000
                    or not isinstance(translation, str) or not 300 <= len(translation) <= 75_000
                    or hashlib.sha256(native.encode()).hexdigest() != correction.get('reviewed_native_sha256')
                    or hashlib.sha256(translation.encode()).hexdigest() != correction.get('reviewed_translation_sha256')
                    or diagnostics.get('source_sha256') != correction.get('reviewed_translation_sha256')
                    or diagnostics.get('request_sha256') != correction.get('rejected_request_sha256')
                    or rejected_sha != correction.get('rejected_response_sha256')
                    or fields != expected_fields
                    or set(correction.get('review_scope') or []) != fields
                    or any(not (isinstance(before[field], str)
                                or ((summary_repair or field == 'ticker_message') and before[field] is None))
                           or not isinstance(correction.get(field), str)
                           or not 1 <= len(correction[field].split()) <= (
                               45 if field == 'english_summary' else 18)
                           or item.get(field) not in (before[field], correction[field])
                           for field in fields)):
                stale.append(item['id'])
                continue
            from government_copy_contract import unsupported_copy_artifacts
            if unsupported_copy_artifacts(translation, {field: correction[field] for field in fields}):
                stale.append(item['id'])
                continue
            item.update({field: correction[field] for field in fields})
            applied.append(item['id'])
            continue
        if correction.get('publisher_date_conflict_copy_only') is True:
            # The retained translation can survive after the native text and
            # rejected model response are unavailable. Repair only a summary
            # checked against the official page; keep classification held.
            allowed = {'id', 'review_origin', 'reviewed_at', 'source_url',
                       'source_evidence_fingerprint', 'reviewed_identity',
                       'reviewed_translation_sha256', 'reviewed_official_excerpt',
                       'publisher_created_date', 'publisher_event_date',
                       'publisher_body_date', 'review_note', 'review_scope',
                       'copy_before', 'publisher_date_conflict_copy_only',
                       'english_summary'}
            translation = item.get('english_translation')
            excerpt = correction.get('reviewed_official_excerpt')
            before = correction.get('copy_before') or {}
            diagnostics = item.get('classification_diagnostics') or {}
            if (set(correction) - allowed
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or item.get('classification_status') != 'needs_review'
                    or item.get('classification_error') != 'unsupported_generated_copy_artifact'
                    or item.get('human_reviewed') or item.get('source_revision_pending')
                    or diagnostics.get('policy_denial')
                    or item.get('text') is not None
                    or not evidence_fingerprint
                    or correction.get('reviewed_identity') != {
                        key: item.get(key) for key in SOURCE_EVIDENCE_FIELDS}
                    or correction.get('source_url') != item.get('url')
                    or not isinstance(translation, str) or not 300 <= len(translation) <= 75_000
                    or hashlib.sha256(translation.encode()).hexdigest()
                        != correction.get('reviewed_translation_sha256')
                    or not isinstance(excerpt, str) or not 100 <= len(excerpt) <= 2000
                    or not isinstance(correction.get('publisher_body_date'), str)
                    or not isinstance(correction.get('english_summary'), str)
                    or correction.get('publisher_created_date') != item.get('published_date')
                    or correction.get('publisher_event_date') != item.get('published_date')
                    or correction.get('publisher_body_date') not in excerpt
                    or correction.get('publisher_body_date', '')[-4:]
                        == correction.get('publisher_created_date', '')[:4]
                    or correction.get('publisher_body_date', '')[-4:]
                        in correction.get('english_summary', '')
                    or correction.get('review_scope') != ['english_summary']
                    or set(before) != {'english_summary'}
                    or not isinstance(before['english_summary'], str)
                    or item.get('english_summary') not in (before['english_summary'],
                                                            correction.get('english_summary'))
                    or not 1 <= len(correction['english_summary'].split()) <= 45):
                stale.append(item['id'])
                continue
            from government_copy_contract import unsupported_copy_artifacts
            if unsupported_copy_artifacts(translation, {
                    'english_summary': correction['english_summary']}):
                stale.append(item['id'])
                continue
            item['english_summary'] = correction['english_summary']
            applied.append(item['id'])
            continue
        if "source_drift_copy_only" in correction:
            # A current official page may differ slightly from the archived
            # extraction. Repair display copy against that independently read
            # page without rewriting the saved extraction, labels or review.
            allowed = {'id', 'review_origin', 'reviewed_at', 'source_url',
                       'source_evidence_fingerprint', 'reviewed_identity',
                       'saved_source_text_sha256', 'saved_source_text_chars',
                       'reviewed_current_source_sha256', 'reviewed_current_source_text_chars',
                       'saved_native_sha256', 'saved_translation_sha256',
                       'rejected_stage', 'rejected_request_sha256',
                       'rejected_response_sha256',
                       'review_note', 'review_scope', 'copy_before',
                       'source_drift_copy_only', 'english_summary', 'ticker_message'}
            before = correction.get('copy_before') or {}
            fields = set(before)
            current_hash = correction.get('reviewed_current_source_sha256')
            rejected_copy = item.get('classification_status') == 'needs_review'
            diagnostics = item.get('classification_diagnostics') or {}
            rejected = diagnostics.get('rejected_output')
            rejected_sha = (hashlib.sha256(json.dumps(rejected, ensure_ascii=False,
                sort_keys=True, separators=(',', ':')).encode()).hexdigest()
                if isinstance(rejected, dict) else None)
            if (correction['source_drift_copy_only'] is not True
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or item.get('classification_status') not in {'provisional', 'needs_review'}
                    or (rejected_copy and (
                        item.get('classification_error') != 'unsupported_generated_copy_artifact'
                        or not all(isinstance(correction.get(key), str) and
                                   len(correction[key]) == 64 for key in (
                                       'saved_native_sha256', 'saved_translation_sha256',
                                       'rejected_request_sha256', 'rejected_response_sha256'))
                        or not isinstance(correction.get('rejected_stage'), str)
                        or (not public and (
                            hashlib.sha256((item.get('text') or '').encode()).hexdigest()
                                != correction.get('saved_native_sha256')
                            or hashlib.sha256((item.get('english_translation') or '').encode()).hexdigest()
                                != correction.get('saved_translation_sha256')
                            or diagnostics.get('stage') != correction.get('rejected_stage')
                            or diagnostics.get('request_sha256') != correction.get('rejected_request_sha256')
                            or rejected_sha != correction.get('rejected_response_sha256')))))
                    or item.get('source_revision_pending') or item.get('human_reviewed')
                    or set(correction) - allowed or not evidence_fingerprint
                    or correction.get('reviewed_identity') != {
                        key: item.get(key) for key in SOURCE_EVIDENCE_FIELDS}
                    or correction.get('source_url') != item.get('url')
                    or correction.get('saved_source_text_sha256') != item.get('source_text_sha256')
                    or correction.get('saved_source_text_chars') != item.get('source_text_chars')
                    or not isinstance(current_hash, str) or len(current_hash) != 64
                    or any(char not in '0123456789abcdef' for char in current_hash)
                    or not isinstance(correction.get('reviewed_current_source_text_chars'), int)
                    or not 80 <= correction['reviewed_current_source_text_chars'] <= 75_000
                    or not fields or not fields <= {'english_summary', 'ticker_message'}
                    or set(correction.get('review_scope') or []) != fields
                    or any(not isinstance(before[field], str)
                           or not isinstance(correction.get(field), str)
                           or not 1 <= len(correction[field].split()) <= (
                               45 if field == 'english_summary' else 18)
                           or item.get(field) not in (before[field], correction[field])
                           for field in fields)):
                stale.append(item['id'])
                continue
            from government_copy_contract import unsupported_copy_artifacts
            if unsupported_copy_artifacts('', {field: correction[field] for field in fields}):
                stale.append(item['id'])
                continue
            item.update({field: correction[field] for field in fields})
            applied.append(item['id'])
            continue
        if "division_only" in correction:
            # Pin the translated model input independently from the native release.
            from government_copy_contract import division_name_only
            proof = correction["division_only"]
            before = proof["before"]
            after = {"status": "excluded", "reason": "incidental_ai_reference"}
            if (not correction.get("copy_only") or not evidence_fingerprint
                    or correction.get("source_url") != item.get("url")
                    or item.get("source_reviewed") or item.get("source_revision_pending")
                    or item.get("model_evaluation_hold") or item.get("withhold_reason")
                    or diagnostics_before_projection.get("policy_denial") or item.get("topics") != []
                    or before.get("status") != "included" or item.get("ai_announcement") not in (before, after)
                    or not division_name_only(before["evidence_quote"])
                    or not division_name_only(proof["native_phrase"])
                    or not ((public and not retained_ai_attempt) or (
                        retained_ai_attempt.get("status") == "completed"
                        and retained_ai_attempt.get("source_sha256") == proof["attempt_sha256"]))):
                stale.append(item["id"])
                continue
            staged = dict(item)
            change = {k: v for k, v in correction.items() if k != "division_only"}
            accepted, held = apply_confirmed_corrections([staged], [change], public=public)
            if held or accepted != [item["id"]]:
                stale.append(item["id"])
                continue
            item.update(staged, ai_announcement=after)
            applied.append(item["id"])
            continue
        if correction.get("notification_copy_only") is True:
            from government_copy_contract import notification_issues
            before, after = correction.get("before"), correction.get("after")
            quote = correction.get("policy_quote", "")
            positions = item.get("viewpoints") or []
            if not (item.get("country_code") == "CA" and item.get("classification_status") == "provisional"
                    and correction.get("review_origin") == "source_reviewed_agent"
                    and correction.get("source_url") == item.get("url")
                    and not item.get("source_revision_pending") and not item.get("human_reviewed")
                    and not item.get("model_evaluation_hold") and not item.get("withhold_reason")
                    and evidence_fingerprint == source_evidence_fingerprint(item)
                    and re.fullmatch("[a-f0-9]{64}", reviewed_hash or "")
                    and item.get("source_text_sha256") in (None, reviewed_hash)
                    and isinstance(before, dict) and before and isinstance(after, dict)
                    and set(before) == set(after) <= {"english_summary", "viewpoint_summary"}
                    and len(positions) == 1 and isinstance(positions[0], dict)
                    and len(notification_issues(quote, before)) == len(before)
                    and not notification_issues(quote, after)
                    and all(isinstance(v, str) and 1 <= len(v.split()) <= 45 for v in after.values())):
                stale.append(item["id"])
                continue
            current = {"english_summary": item.get("english_summary"),
                       "viewpoint_summary": positions[0].get("summary")}
            if any(current[k] not in (before[k], after[k]) for k in before):
                stale.append(item["id"])
                continue
            # A legacy summary repair must also check retained evidence, even
            # when the classifier will never see this record again.
            source = correction.get("reviewed_source_text", "")
            current_quotes = [item.get("evidence_quote"), positions[0].get("evidence_quote")]
            prior = correction.get("quote_before", current_quotes)
            target = correction.get("quote_after", current_quotes)
            if not (isinstance(source, str) and hashlib.sha256(source.encode()).hexdigest() == reviewed_hash
                    and quote in source and current_quotes in (prior, target)
                    and isinstance(target, list) and len(target) == 2
                    and all(isinstance(q, str) and q in source for q in target)
                    and (target == current_quotes or all(q.strip() for q in target))):
                stale.append(item["id"])
                continue
            if target != current_quotes:
                item["evidence_quote"] = target[0]
                positions = [dict(positions[0], evidence_quote=target[1])]
                item["viewpoints"] = positions
            if "english_summary" in after:
                item["english_summary"] = after["english_summary"]
            if "viewpoint_summary" in after:
                item["viewpoints"] = [dict(positions[0], summary=after["viewpoint_summary"])]
            applied.append(item["id"])
            continue
        if "quote_edits" in correction:
            patch = reviewed_quote_patch(item, correction)
            if patch and item["id"] == "aec740c964393c8ae4f6" and not public:
                # The original recovered labels cite the same import restriction.
                # Never remove fresh evidence or expose retained fields publicly.
                original = correction["quote_context"]["evidence_quote"]
                extra = dict(cyber=original, sovereignty_borders=original)
                checks = item.get("topic_evidence")
                if (item.get("recovered_topic_evidence") not in (extra, {})
                        or hashlib.sha256(json.dumps(checks, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                            not in ("425d2696056f8e4f1947f0f004baccb8b1a2dbaa6c2ce63773cb8867068c653d",
                                    "5ac9f628036b0262c03f6116e717328f027a40a5d6a70d53cfe5d3f9f7f27739")):
                    patch = None
                else:
                    body = correction["reviewed_source_text"]
                    water = body[body.index("H.R. 11424,"):body.index("; and S. 257,")]
                    patch.update(recovered_topic_evidence={}, topic_evidence=dict(
                        checks, water=water, civil_protection=water, climate_environment=water))
            if patch and 'bill_evidence' in correction:
                # Restore one complete provision per topic. Private evidence
                # is never copied into the public projection.
                fields = ('topic_evidence', 'recovered_topic_evidence')
                current = {k:item.get(k) for k in fields}
                before = correction['private_before']
                after = correction['private_after']
                quotes = correction['bill_evidence']
                if (item['id'] != '1dc6b24ca4db3da3c132'
                        or patch['source_text_sha256'] != '3224edeeeb076a1b07b4e83f95fba6e13d0fbf3f3271695270140307407dd85c'
                        or item.get('topics') != correction['original_topics']
                        or set(quotes) != set(item['topics'])
                        or any(not quote or quote not in correction['reviewed_source_text'] for quote in quotes.values())
                        or (not public and (current not in (before, after) or set(after) != set(fields)
                            or any(after[k] != {code:quotes[code] if passage else ''
                                    for code, passage in before[k].items()} for k in fields)))):
                    patch = None
                elif not public:
                    patch.update(copy.deepcopy(after))
            if patch and 'hub_finance_before' in correction:
                prior = correction['hub_finance_before']
                revised = dict(topics=['economic_financial_security'], secondary_narratives=[],
                               short_rationale='The financing guideline requires controls against systemic financial risks. It identifies no technology dependency or supply-chain threat.')
                if (item['id'] != 'bbbbf8aee3de370c7727'
                        or correction.get('reviewed_source_sha256') != 'ecdfae28284bb1fcde14d1235fac4f47493e9af4f1f52501e37d476029fe9ebe'
                        or item.get('primary_narrative') != 'economic_financial_security'
                        or item.get('topic_evidence') or item.get('recovered_topic_evidence')
                        or prior.get('topics') != revised['topics'] + ['technology_supply_chains']
                        or prior.get('secondary_narratives') != ['technology_supply_chains']
                        or {k:item.get(k) for k in revised} not in (prior, revised)):
                    patch = None
                else:
                    patch.update(revised)
            if patch and 'commemoration_before' in correction:
                prior = correction['commemoration_before']
                revised = dict(topics=['sovereignty_borders'], secondary_narratives=[],
                               short_rationale='Xi makes a territorial claim about Taiwan and opposes independence. His account of the party’s historical role describes no separate threat to political institutions.')
                if (item['id'] != 'bd54c3b39bba4390e386'
                        or correction.get('reviewed_source_sha256') != '7a789277756a39e15888900d9189b3f4ba6bfb0599c3c37bf3c04bf9ab0ea086'
                        or item.get('primary_narrative') != 'sovereignty_borders'
                        or item.get('topic_evidence') or item.get('recovered_topic_evidence')
                        or prior.get('topics') != revised['topics'] + ['political_institutions']
                        or prior.get('secondary_narratives') != ['political_institutions']
                        or {k:item.get(k) for k in revised} not in (prior, revised)):
                    patch = None
                else:
                    patch.update(revised)
            if patch and 'png_agenda_before' in correction:
                prior = correction['png_agenda_before']
                revised = dict(topics=['sovereignty_borders', 'diplomacy_alliances'],
                               secondary_narratives=['diplomacy_alliances'],
                               short_rationale='Marape backed China’s territorial claims and proposed multilateral coordination for regional stability. The leaders listed energy, minerals and environmental cooperation without specifying a risk or protective measure.')
                sectors = ['energy', 'critical_minerals_resources', 'climate_environment']
                if (item['id'] != 'bf14e62ceb2daaaf44d7'
                        or reviewed_hash != 'b372656ee41e8bec6c4b4f26d49e6d27ba152a297b077c23f6cafb0212df064b'
                        or item.get('primary_narrative') != 'sovereignty_borders'
                        or item.get('topic_evidence') or item.get('recovered_topic_evidence')
                        or prior.get('topics') != revised['topics'] + sectors
                        or prior.get('secondary_narratives') != revised['secondary_narratives'] + sectors
                        or {k:item.get(k) for k in revised} not in (prior, revised)):
                    patch = None
                else:
                    patch.update(revised)
            if patch and 'sofia_before' in correction:
                prior = correction['sofia_before']
                revised = dict(topics=['diplomacy_alliances','sovereignty_borders'],
                               secondary_narratives=['sovereignty_borders'],
                               short_rationale="Iotova reaffirmed Bulgaria’s one-China policy and offered coordination on peaceful dispute resolution. Wang affirmed Bulgaria’s territorial integrity and sought support for China’s core interests. Neither identified a specific armed conflict.")
                if (item['id'] != 'b6bcba09295604e66207'
                        or correction.get('reviewed_source_sha256') != '23d2e53b90bce8e300ed07d2d90f690be885378e234ccb7595dfd5c3d8e67933'
                        or item.get('primary_narrative') != 'diplomacy_alliances'
                        or item.get('topic_evidence') or item.get('recovered_topic_evidence')
                        or prior.get('topics') != revised['topics'] + ['armed_conflict']
                        or {k:item.get(k) for k in revised} not in (prior, revised)):
                    patch = None
                else:
                    patch.update(revised)
            if patch is None:
                stale.append(item["id"])
                continue
            item.update(patch)
            applied.append(item["id"])
            continue
        if "literal_evidence_only" in correction:
            # Legacy evidence can paraphrase a passage even when the prose is
            # accurate. Bind only the quotation to a complete reviewed source.
            body = correction.get("reviewed_source_text")
            replacement = correction.get("evidence_quote")
            prior = correction.get("quote_before")
            scope = correction.get("review_scope")
            publication = {}
            original = item
            if scope == ["evidence_quote", "published_date", "published_at"]:
                # An evening Canadian statement can have a next-day UTC
                # index date. Require explicit issuance and both publisher
                # metadata fields. Never infer publication from an event.
                try:
                    day = dt.date.fromisoformat(correction["statement_issued"])
                    published = dt.datetime.fromisoformat(correction["statement_date_published"])
                except (KeyError, ValueError, TypeError):
                    stale.append(item["id"])
                    continue

                def day_fields(date):
                    midnight = dt.datetime.combine(date, dt.time(), ZoneInfo("America/Toronto"))
                    return dict(published_date=date.isoformat(),
                                published_at=midnight.astimezone(dt.timezone.utc).isoformat())

                publication = day_fields(day)
                previous = day_fields(day + dt.timedelta(days=1))
                original = {**item, **previous}
                prefix = f"{item.get('title')} From: Competition Bureau Canada News release On {day:%B} {day.day}, {day.year}, "
                if not (item.get("country_code") == "CA" and item.get("publication_precision") == "day"
                        and not item.get("source_reviewed")
                        and str(item.get("url")).startswith("https://www.canada.ca/en/competition-bureau/news/")
                        and published.date() == day and isinstance(body, str) and body.startswith(prefix)
                        and "issued the following statement" in body[len(prefix):len(prefix)+180]
                        and {k: item.get(k) for k in publication} in (previous, publication)
                        and correction.get("reviewed_identity") == {k: original.get(k) for k in SOURCE_EVIDENCE_FIELDS}
                        and correction.get("source_evidence_fingerprint_after")
                            == source_evidence_fingerprint({**item, **publication})):
                    stale.append(item["id"])
                    continue
                scope = ["evidence_quote"]
            positions = None
            paired = scope == ["evidence_quote", "viewpoints[0].evidence_quote",
                               "viewpoints[1].evidence_quote", "ticker_message",
                               "roles[0].evidence_quote"]
            if paired:
                role = correction.get("prior_role")
                if not (isinstance(role, dict) and role.get("evidence_quote") == prior
                        and item.get("roles") in ([role], [dict(role, evidence_quote=replacement)])):
                    stale.append(item["id"])
                    continue
                before = correction.get("prior_viewpoints")
                passages = correction.get("viewpoint_quotes")
                ticker = correction.get("ticker_message")
                if not (isinstance(before, list) and len(before) == 2
                        and all(isinstance(v, dict) and v.get("evidence_quote") for v in before)
                        and isinstance(passages, list) and len(passages) == 2
                        and isinstance(body, str)
                        and all(isinstance(q, str) and 12 <= len(q.strip()) <= 500
                                and q in body for q in passages)
                        and isinstance(ticker, str) and 1 <= len(ticker.split()) <= 18
                        and correction.get("ticker_before")
                        and item.get("ticker_message") in (correction["ticker_before"], ticker)):
                    stale.append(item["id"])
                    continue
                positions = [dict(v, evidence_quote=q) for v, q in zip(before, passages)]
                if item.get("viewpoints") not in (before, positions):
                    stale.append(item["id"])
                    continue
            elif scope == ["evidence_quote", "viewpoints[0].evidence_quote"]:
                before = correction.get("prior_viewpoint")
                passage = correction.get("viewpoint_quote")
                if not (isinstance(before, dict) and isinstance(passage, str)
                        and isinstance(body, str) and 12 <= len(passage.strip()) <= 500
                        and passage in body and before.get("evidence_quote")):
                    stale.append(item["id"])
                    continue
                positions = [dict(before, evidence_quote=passage)]
                if item.get("viewpoints") not in ([before], positions):
                    stale.append(item["id"])
                    continue
            if not (correction["literal_evidence_only"] is True
                    and correction.get("review_origin") == "source_reviewed_agent"
                    and (scope == ["evidence_quote"] or positions is not None)
                    and correction.get("source_url") == item.get("url")
                    and evidence_fingerprint == source_evidence_fingerprint(original)
                    and item.get("classification_status") == "provisional"
                    and not any(item.get(k) for k in ("human_reviewed", "source_revision_pending",
                                                     "model_evaluation_hold", "withhold_reason"))
                    and isinstance(body, str) and len(body) == item.get("source_text_chars")
                    and hashlib.sha256(body.encode()).hexdigest() == reviewed_hash
                    and reviewed_hash == correction.get("source_text_sha256")
                    and item.get("source_text_sha256") in (None, reviewed_hash)
                    and isinstance(prior, str) and prior.strip()
                    and item.get("evidence_quote") in (prior, replacement)
                    and isinstance(replacement, str) and 12 <= len(replacement.strip()) <= 500
                    and replacement in body):
                stale.append(item["id"])
                continue
            if paired:
                item["ticker_message"] = ticker
                item["roles"] = [dict(role, evidence_quote=replacement)]
            if positions is not None:
                item["viewpoints"] = positions
            item.update(publication)
            item["evidence_quote"] = replacement
            item["source_text_sha256"] = reviewed_hash
            applied.append(item["id"])
            continue
        if 'croatia_ticker_before' in correction:
            # Review the native passage without replacing translated evidence or AI decisions.
            prior = correction['croatia_ticker_before']
            body = correction.get('reviewed_source_text', '')
            expected = {
                'ae0f338463058996a503': 'babe05dacd7e533d98c7a64a68bb6b5afcf79f444f3094b8b690635d9ee82910',
                'b0268bfa52b096ddbd2d': 'd2a14f5d7adaae1956eeda09026bc75ced23e514e063ddede25712718fbaa159',
            }
            revised = correction['croatia_ticker_after']
            if (item['id'] not in expected or item.get('country_code') != 'HR'
                    or correction.get('review_origin') != 'source_reviewed_agent'
                    or item.get('classification_status') != 'provisional'
                    or not evidence_fingerprint or reviewed_hash != expected[item['id']]
                    or len(body) != item.get('source_text_chars')
                    or hashlib.sha256(body.encode()).hexdigest() != reviewed_hash
                    or any(item.get(k) for k in ('human_reviewed','source_revision_pending',
                                                 'source_reviewed','model_evaluation_hold','withhold_reason'))
                    or set(prior) != set(revised) or set(prior) != {'ticker_message','short_rationale'}
                    or not 1 <= len(revised['ticker_message'].split()) <= 18
                    or not revised['short_rationale'].strip()
                    or item.get('topics') != correction.get('topics_before')
                    or {k:item.get(k) for k in prior} not in (prior, revised)):
                stale.append(item['id'])
                continue
            item.update(revised, source_text_sha256=reviewed_hash)
            applied.append(item['id'])
            continue
        if "copy_only" in correction:
            # A bounded wording repair must not certify or change the remaining
            # classification, AI decision, signed history or private request pins.
            allowed = {"id", "review_origin", "reviewed_at", "source_url",
                       "reviewed_source_sha256", "source_text_sha256",
                       "source_evidence_fingerprint", "source_evidence_fingerprint_after",
                       "review_note", "review_scope", "reviewed_identity", "copy_only",
                       "copy_before", "english_summary", "ticker_message"}
            before = correction.get("copy_before") or {}
            fields = set(before)
            if (correction["copy_only"] is not True
                    or item.get("source_revision_pending")
                    or correction.get("review_origin") != "source_reviewed_agent"
                    or item.get("classification_status") != "provisional"
                    or not reviewed_hash or len(reviewed_hash) != 64
                    or any(char not in "0123456789abcdef" for char in reviewed_hash)
                    or reviewed_hash != correction.get("source_text_sha256")
                    or not evidence_fingerprint or set(correction) - allowed
                    or not fields or not fields <= {"english_summary", "ticker_message"}
                    or set(correction.get("review_scope") or []) != fields
                    or any(not isinstance(before[field], str)
                           or not isinstance(correction.get(field), str)
                           or not 1 <= len(correction[field].split()) <= (45 if field == "english_summary" else 18)
                           or item.get(field) not in (before[field], correction[field])
                           for field in fields)):
                stale.append(item["id"])
                continue
            item.update({field: correction[field] for field in fields})
            item["source_text_sha256"] = correction["source_text_sha256"]
            applied.append(item["id"])
            continue
        if "ai_copy_only" in correction:
            # Edit one included announcement copy field after native-source review;
            # never requalify it, certify other fields, or replace its model seed.
            allowed = {"id", "review_origin", "reviewed_at", "source_url",
                       "reviewed_source_sha256", "reviewed_source_text",
                       "source_evidence_fingerprint", "reviewed_identity",
                       "review_note", "review_scope", "ai_copy_only",
                       "ai_quote_boundary_only",
                       "ai_announcement_before", "ai_announcement",
                       "native_decision_quote", "native_ai_quote"}
            before, after = correction.get("ai_announcement_before"), correction.get("ai_announcement")
            source = correction.get("reviewed_source_text")
            scope=correction.get('review_scope')
            headline_only=scope==['ai_announcement.headline']
            summary_only=scope==['ai_announcement.summary']
            quote_only=(scope==['ai_announcement.evidence_quote']
                        and correction.get('ai_quote_boundary_only') is True)
            changed_field='headline' if headline_only else ('evidence_quote' if quote_only else 'summary')
            valid = (correction["ai_copy_only"] is True
                     and correction.get("review_origin") == "source_reviewed_agent"
                     and (item.get("classification_status") == "provisional"
                          or ((summary_only or quote_only or (headline_only
                              and item.get('source_text_sha256') == reviewed_hash
                              and retained_body in (None, source)
                              and not diagnostics_before_projection.get('policy_denial')
                              and not item.get('model_evaluation_hold') and not item.get('withhold_reason')
                              and not item.get('source_reviewed')
                              and ((public and not retained_ai_attempt) or (
                                  retained_ai_attempt.get('status') == 'completed'
                                  and retained_ai_attempt.get('source_sha256') == reviewed_hash))))
                              and item.get('classification_status')=='needs_review'
                              and item.get('classification_error')=='unsupported_generated_copy_artifact'))
                     and not item.get("source_revision_pending")
                     and retained_ai_attempt.get("status") not in {"started", "failed"}
                     and not set(correction) - allowed
                     and (headline_only or summary_only or quote_only)
                     and ('ai_quote_boundary_only' not in correction or quote_only)
                     and bool(evidence_fingerprint) and bool(reviewed_hash)
                     and len(reviewed_hash) == 64
                     and isinstance(source, str) and 300 <= len(source) <= 75_000
                     and hashlib.sha256(source.encode()).hexdigest() == reviewed_hash
                     and (item.get('classification_status') != 'needs_review'
                          or not isinstance(item.get('text'), str)
                          or hashlib.sha256(item['text'].encode()).hexdigest()
                              == reviewed_hash)
                     and isinstance(before, dict) and isinstance(after, dict)
                     and set(before) == set(after) == {"status", "evidence_quote", "headline", "summary"}
                     and all(isinstance(value, str) for value in [*before.values(), *after.values()])
                     and before.get("status") == after.get("status") == "included"
                     and before.get(changed_field) != after.get(changed_field)
                     and all(before[key] == after[key] for key in before if key != changed_field)
                     and item.get("ai_announcement") in (before, after))
            if valid:
                from collect_government_news import ai_reference, has_explicit_ai_copy
                from government_copy_contract import unsupported_copy_artifacts,copy_fact_issues
                if quote_only:
                    from government_copy_contract import (numbered_quote_prefix,
                        numbered_quote_crosses_ordinal_item)
                    valid=((numbered_quote_prefix(source,before['evidence_quote'])==after['evidence_quote']
                            or numbered_quote_crosses_ordinal_item(source,before['evidence_quote'])==after['evidence_quote'])
                           and after['evidence_quote'] in source
                           and ai_reference(after['evidence_quote'])
                           and not (item.get('classification_diagnostics') or {}).get('policy_denial'))
                quotes = [correction.get("native_decision_quote"), correction.get("native_ai_quote")]
                valid = valid and (all(isinstance(quote, str) and 20 <= len(quote) <= 800
                             and quote in source for quote in quotes)
                         and ai_reference(quotes[1])
                         and 1 <= len(after["headline"].split()) <= 18
                         and has_explicit_ai_copy(after["headline"])
                         and 1<=len(after['summary'].split())<=45
                         and has_explicit_ai_copy(after['summary'])
                         and not unsupported_copy_artifacts(source,{'ticker_message':after['headline'],'short_english_summary':after['summary']})
                         and not copy_fact_issues(source,{'ticker_message':after['headline'],'short_english_summary':after['summary']}))
            if not valid:
                stale.append(item["id"])
                continue
            item["ai_announcement"] = dict(after)
            applied.append(item["id"])
            continue
        if correction.get('ai_incidental_future_exclusion') is True:
            # A source-reviewed false positive may also have an unfinished
            # summary. Pin both original fields and change them atomically;
            # never reopen a signed, revised, or failed model decision.
            allowed = {'id','review_origin','reviewed_at','source_url',
                       'reviewed_source_sha256','reviewed_source_text',
                       'source_evidence_fingerprint','source_identity_fingerprint',
                       'reviewed_identity',
                       'ai_announcement_attempt_source_sha256','native_ai_quote',
                       'review_note','review_scope','ai_incidental_future_exclusion',
                       'copy_before','english_summary','ai_announcement_before',
                       'ai_announcement_after'}
            native = correction.get('reviewed_source_text')
            old_summary = (correction.get('copy_before') or {}).get('english_summary')
            new_summary = correction.get('english_summary')
            before, after = (correction.get('ai_announcement_before'),
                             correction.get('ai_announcement_after'))
            from government_copy_contract import (
                ai_quote_only_generic_future_trend, unsupported_copy_artifacts)
            valid = (not set(correction)-allowed
                     and correction.get('review_origin')=='source_reviewed_agent'
                     and correction.get('source_url')==item.get('url')
                     and correction.get('source_identity_fingerprint')==source_identity_fingerprint(item)
                     and evidence_fingerprint==source_evidence_fingerprint(item)
                     and correction.get('reviewed_identity')=={
                         key:item.get(key) for key in SOURCE_EVIDENCE_FIELDS}
                     and correction.get('review_scope')==['english_summary','ai_announcement']
                     and item.get('classification_status')=='provisional'
                     and not item.get('human_reviewed')
                     and not item.get('source_revision_pending')
                     and not item.get('source_text_sha256')
                     and (public or (retained_ai_attempt.get('status')=='completed'
                          and retained_ai_attempt.get('source_sha256')==correction.get('ai_announcement_attempt_source_sha256')))
                     and isinstance(native,str) and 1000<=len(native)<=75_000
                     and hashlib.sha256(native.encode()).hexdigest()==reviewed_hash
                     and isinstance(correction.get('native_ai_quote'),str)
                     and correction['native_ai_quote'] in native
                     and isinstance(before,dict) and before.get('status')=='included'
                     and ai_quote_only_generic_future_trend(before.get('evidence_quote'))
                     and after=={'status':'excluded','reason':'incidental_future_ai_reference'}
                     and isinstance(old_summary,str) and isinstance(new_summary,str)
                     and 1<=len(new_summary.split())<=45
                     and not unsupported_copy_artifacts(native,{'english_summary':new_summary})
                     and ((item.get('english_summary')==old_summary and item.get('ai_announcement')==before)
                          or (item.get('english_summary')==new_summary and item.get('ai_announcement')==after)))
            if not valid:
                stale.append(item['id']);continue
            item['english_summary']=new_summary
            item['ai_announcement']=dict(after)
            applied.append(item['id'])
            continue
        if (correction.get('ai_broad_list_exclusion') is True
                or correction.get('ai_credential_only_exclusion') is True
                or correction.get('ai_context_exclusion') is True
                or correction.get('ai_discussion_only_exclusion') is True):
            # An independently read original can reject an already published
            # list-only AI verdict without changing the security classification.
            # The exact old verdict, archive identity and source body are pinned;
            # model failures, source revisions and signed reviews stay untouched.
            allowed = {'id','review_origin','reviewed_at','source_url',
                       'reviewed_source_sha256','reviewed_source_text',
                       'source_evidence_fingerprint','source_identity_fingerprint',
                       'review_note','ai_broad_list_exclusion','ai_context_exclusion',
                       'ai_credential_only_exclusion','ai_discussion_only_exclusion','native_discussion_quote','session_copy_before',
                       'reviewed_classification_status',
                       'ai_announcement_before','ai_announcement_after'}
            source = correction.get('reviewed_source_text')
            before = correction.get('ai_announcement_before')
            after = correction.get('ai_announcement_after')
            reviewed_status = correction.get('reviewed_classification_status','needs_review')
            credential_only = correction.get('ai_credential_only_exclusion') is True
            context_only = correction.get('ai_context_exclusion') is True
            discussion = correction.get('ai_discussion_only_exclusion') is True
            # A held security review may lack length metadata. A native heading
            # can only be excluded against the exact saved body or public projection.
            held_heading = (discussion and reviewed_status == 'needs_review'
                and item.get('classification_error') == 'topic_review_ai_evidence_not_explicit'
                and item.get('source_text_chars') is None
                and isinstance(before, dict)
                and correction.get('native_discussion_quote') == before.get('evidence_quote')
                and (public or bool(item.get('text') and item['text'] == source))
                and retained_ai_attempt.get('source_sha256') in (None, reviewed_hash))
            valid = (sum((correction.get('ai_broad_list_exclusion') is True,
                          credential_only, discussion, context_only)) == 1
                     and ('native_discussion_quote' not in correction or discussion)
                     and not set(correction)-allowed
                     and correction.get('review_origin')=='source_reviewed_agent'
                     and correction.get('source_url')==item.get('url')
                     and correction.get('source_identity_fingerprint')==source_identity_fingerprint(item)
                     and evidence_fingerprint==source_evidence_fingerprint(item)
                     and reviewed_status in {'needs_review','provisional'}
                     and item.get('classification_status')==reviewed_status
                     and (held_heading or item.get('classification_error') in {
                         'topic_review_invalid_rationale_or_ticker',
                         'invalid_focused_ai_evidence_or_copy',
                         'unsupported_generated_copy_artifact'}
                          if reviewed_status=='needs_review'
                          else not item.get('classification_error'))
                     and not item.get('source_revision_pending')
                     and retained_ai_attempt.get('status') not in {'started','failed'}
                     and not (item.get('classification_diagnostics') or {}).get('policy_denial')
                     and isinstance(source,str) and 300<=len(source)<=75_000
                     and reviewed_hash==hashlib.sha256(source.encode()).hexdigest()
                     and item.get('source_text_sha256') in (None,reviewed_hash)
                     and (not item.get('text') or
                          hashlib.sha256(item['text'].encode()).hexdigest()==reviewed_hash)
                     and isinstance(before,dict) and before.get('status')=='included'
                     and after=={'status':'excluded','reason':(
                         'incidental_ai_reference' if context_only else
                         'discussion_only' if discussion else 'personnel_expertise_only' if credential_only
                         else 'passing_sector_or_agenda_list')}
                     and item.get('ai_announcement') in (before,after))
            if valid and context_only:
                from government_copy_contract import ai_context_only
                quote = before.get('evidence_quote')
                held_context = (reviewed_status == 'needs_review'
                                and item.get('classification_error') == 'unsupported_generated_copy_artifact')
                provisional_context = (reviewed_status == 'provisional'
                                       and not item.get('human_reviewed')
                                       and isinstance(quote, str) and bool(quote)
                                       and source.endswith(quote) and source.count(quote) == 1
                                       and not re.search(r'\b(?:AI|artificial intelligence)\b',
                                                         source[:-len(quote)], re.I))
                valid = ((held_context or provisional_context)
                         and not item.get('source_reviewed') and not item.get('model_evaluation_hold')
                         and not item.get('withhold_reason') and not diagnostics_before_projection.get('policy_denial')
                         and retained_body in (None,source)
                         and ((public and not retained_ai_attempt) or (
                            retained_ai_attempt.get('status') == 'completed'
                            and retained_ai_attempt.get('source_sha256') == reviewed_hash))
                         and isinstance(quote,str) and quote in source and ai_context_only(quote))
            elif valid and discussion:
                from government_copy_contract import ai_quote_only_discussion
                native = correction.get('native_discussion_quote')
                valid = (isinstance(native,str) and 25 <= len(native) <= 500
                         and native in source and source.count(native)==1
                         and (held_heading or len(source)==item.get('source_text_chars'))
                         and not item.get('model_evaluation_hold')
                         and not item.get('withhold_reason')
                         and isinstance(before.get('evidence_quote'),str)
                         and ai_quote_only_discussion(before['evidence_quote']))
            elif valid:
                from government_copy_contract import (ai_quote_only_middle_of_list,
                                                      ai_quote_only_credential)
                valid=(isinstance(before.get('evidence_quote'),str)
                       and before['evidence_quote'] in source
                       and (ai_quote_only_credential(source,before['evidence_quote'])
                            if credential_only else
                            ai_quote_only_middle_of_list(before['evidence_quote'])))
            session_patch = {}
            if valid and 'session_copy_before' in correction:
                prior_copy = correction['session_copy_before']
                valid = (discussion and item.get('country_code') == 'IS'
                         and reviewed_status == 'provisional'
                         and not item.get('human_reviewed') and not item.get('source_reviewed')
                         and isinstance(prior_copy, dict)
                         and set(prior_copy) == {'ticker_message', 'short_rationale'}
                         and all(isinstance(v, str) for v in prior_copy.values()))
                if valid:
                    session_patch = {k: iceland_session_terms(source, v) for k, v in prior_copy.items()}
                    valid = all(v != prior_copy[k] and item.get(k) in (prior_copy[k], v)
                                for k, v in session_patch.items())
            if not valid:
                stale.append(item['id']);continue
            item.update(session_patch)
            item['ai_announcement']=dict(after)
            applied.append(item['id'])
            continue
        if "ai_announcement_only" in correction:
            # An independently reviewed source verdict is not a replay of the
            # failed model request. Preserve its private seed and hold unchanged,
            # and do not certify unrelated topics, roles, translation or copy.
            allowed = {"id", "review_origin", "reviewed_at", "source_url",
                       "reviewed_source_sha256", "source_text_sha256",
                       "source_evidence_fingerprint", "review_note",
                       "ai_announcement_only", "ai_announcement_before",
                       "reviewed_ai_announcement", "translation_evidence",
                       "translated_text_chars", "resolves_ai_quote_failure"}
            resolution = correction.get("resolves_ai_quote_failure") or {}
            failed_verdict = {"status": "unverified", "reason":
                              "ModelOutputError:ai_announcement_quote_lacks_ai"}
            seed_sha = (translation or {}).get("translation_sha256")
            pin_matches = (
                retained_ai_attempt.get("status") == "failed"
                and retained_ai_attempt.get("error_type") == "ModelOutputError"
                and retained_ai_attempt.get("error") == "ai_announcement_quote_lacks_ai"
                and retained_ai_attempt.get("validation_note") == "ai_announcement_quote_lacks_ai"
                and retained_ai_attempt.get("request_number") == 2
                and retained_ai_attempt.get("source_sha256") == seed_sha
                and hashlib.sha256(retained_ai_attempt.get("source", "").encode()).hexdigest() == seed_sha)
            reviewed_ai = correction.get("reviewed_ai_announcement")
            if (not isinstance(reviewed_ai, dict)
                    or set(reviewed_ai) != {"substantive", "evidence_quote", "headline", "summary"}
                    or type(reviewed_ai.get("substantive")) is not bool
                    or any(not isinstance(reviewed_ai.get(key), str)
                           for key in ("evidence_quote", "headline", "summary"))):
                stale.append(item["id"])
                continue
            try:
                from collect_government_news import validate_ai_announcement_output
                decision = validate_ai_announcement_output(
                    translation["english_translation"], correction["reviewed_ai_announcement"])
            except (KeyError, TypeError, ValueError, RuntimeError):
                stale.append(item["id"])
                continue
            already_applied = (
                item.get("ai_announcement") == decision
                and item.get("ai_announcement_source_reviewed_sha256") == seed_sha
                and item.get("source_text_sha256") == reviewed_hash)
            if (correction["ai_announcement_only"] is not True
                    or set(correction) - allowed
                    or correction.get("review_origin") != "source_reviewed_agent"
                    or item.get("classification_status") != "provisional"
                    or not reviewed_hash or len(reviewed_hash) != 64
                    or any(char not in "0123456789abcdef" for char in reviewed_hash)
                    or reviewed_hash != correction.get("source_text_sha256")
                    or not evidence_fingerprint or not translation
                    or resolution != {"source_sha256": seed_sha,
                                      "error": "ai_announcement_quote_lacks_ai", "request_number": 2}
                    or correction.get("ai_announcement_before") != failed_verdict
                    or not ((item.get("ai_announcement") == failed_verdict and pin_matches)
                            or (already_applied and (not retained_ai_attempt or pin_matches)))):
                stale.append(item["id"])
                continue
            item["ai_announcement"] = decision
            item["ai_announcement_review_version"] = 1
            item["ai_announcement_source_reviewed_sha256"] = seed_sha
            item["source_text_sha256"] = reviewed_hash
            applied.append(item["id"])
            continue
        reviewed_ai = correction.get("reviewed_ai_announcement")
        ai_decision = None
        if reviewed_ai is not None:
            # This path repairs only legacy copy-only screens after complete
            # source review. It cannot release model failures or overwrite a
            # completed source decision. Signed decisions were protected above.
            if (not isinstance(reviewed_ai, dict)
                    or set(reviewed_ai) != {"substantive", "evidence_quote", "headline", "summary"}
                    or type(reviewed_ai.get("substantive")) is not bool
                    or any(not isinstance(reviewed_ai.get(key), str) for key in ("evidence_quote", "headline", "summary"))
                    or not translation or not reviewed_hash or not evidence_fingerprint
                    or correction.get("review_origin") != "source_reviewed_agent"
                    or (item.get("ai_announcement_attempt") or {}).get("status") in {"started", "failed"}):
                stale.append(item["id"])
                continue
            try:
                from collect_government_news import validate_ai_announcement_output
                ai_decision = validate_ai_announcement_output(
                    translation["english_translation"], reviewed_ai)
            except (KeyError, TypeError, ValueError, RuntimeError):
                stale.append(item["id"])
                continue
            previous = item.get("ai_announcement") or {}
            if previous not in ({"status": "excluded", "reason": "no_ai_in_saved_monitor_record"}, ai_decision):
                stale.append(item["id"])
                continue
        if correction.get("literal_quotes_source_bound"):
            # A reviewed copy correction may also repair legacy quotations.
            # Bind every replacement passage to the retained complete source;
            # never accept a reconstructed quote from a summary or model claim.
            source = correction.get("reviewed_source_text")
            quoted = {key: correction[key] for key in ("evidence_quote", "roles", "viewpoints")
                      if key in correction}
            if (correction.get("review_origin") != "source_reviewed_agent"
                    or not isinstance(source, str) or not 300 <= len(source) <= 75_000
                    or not reviewed_hash or hashlib.sha256(source.encode()).hexdigest() != reviewed_hash
                    or not quoted):
                stale.append(item["id"])
                continue
            from collect_government_news import source_contains_quotes
            if not source_contains_quotes(source, quoted):
                stale.append(item["id"])
                continue
        if correction.get("publication_timestamp_only") is True:
            # A CMS update can give an old Canadian release a new index and
            # JSON-LD date. Change only the two display/sort dates when an
            # independently read original dateline and exact body are pinned.
            allowed = {"id", "review_origin", "reviewed_at", "source_url",
                       "reviewed_source_sha256", "source_text_sha256",
                       "source_evidence_fingerprint", "source_evidence_fingerprint_after",
                       "reviewed_identity", "reviewed_source_text",
                       "publication_dateline", "review_note", "review_scope",
                       "publication_timestamp_only", "publication_before",
                       "publication_after"}
            before, after = correction.get("publication_before"), correction.get("publication_after")
            source, dateline = correction.get("reviewed_source_text"), correction.get("publication_dateline")
            valid = (not set(correction) - allowed
                     and correction.get("review_origin") == "source_reviewed_agent"
                     and item.get("country_code") == "CA"
                     and not item.get("source_revision_pending")
                     and isinstance(source, str) and 80 <= len(source) <= 75_000
                     and hashlib.sha256(source.encode()).hexdigest() == reviewed_hash
                     and reviewed_hash == correction.get("source_text_sha256")
                     and item.get("source_text_sha256") == reviewed_hash
                     and isinstance(dateline, str) and dateline in source
                     and bool(re.search(r"\s+[–—-]\s+\S.{1,120}\s+[–—-]\s+\S", dateline))
                     and isinstance(before, dict) and isinstance(after, dict)
                     and set(before) == set(after) == {"published_at", "published_date"}
                     and set(correction.get("review_scope") or []) == set(after)
                     and all(item.get(key) in (before[key], after[key]) for key in after)
                     and correction.get("reviewed_identity") == {
                         key: (before["published_at"] if key == "published_at" else item.get(key))
                         for key in SOURCE_EVIDENCE_FIELDS}
                     and correction.get("source_evidence_fingerprint_after")
                         == source_evidence_fingerprint({**item, **after}))
            if valid:
                try:
                    from collect_government_news import CANADA_DATELINE
                    date_match = CANADA_DATELINE.fullmatch(dateline)
                    original_day = dt.datetime.strptime(" ".join(date_match.groups()), "%B %d %Y").date()
                    instant = dt.datetime.fromisoformat(after["published_at"])
                    local = instant.astimezone(ZoneInfo("America/Toronto"))
                    valid = (instant.tzinfo is not None
                             and original_day.isoformat() == after["published_date"]
                             and local.date() == original_day
                             and local.hour == local.minute == local.second == 0)
                except (AttributeError, TypeError, ValueError):
                    valid = False
            if not valid:
                stale.append(item["id"])
                continue
            item.update(after)
            applied.append(item["id"])
            continue
        if correction.get("publication_date_only"):
            # A source-date repair must also work on unclassified and held records.
            item["published_date"] = correction["published_date"]
            applied.append(item["id"])
            continue
        if correction.get("withhold_reason") == "full_source_unavailable":
            # A source stub must not appear as a classified government article.
            # Preserve its ID and source metadata for a later source review.
            for key in ("english_summary", "ticker_message", "short_rationale",
                        "evidence_quote", "relevance", "topics", "roles",
                        "viewpoints", "viewpoint_structure", "evidence_status",
                        "confidence", "review_sample", "calibration_item"):
                item.pop(key, None)
            item.update(classification_status="source_incomplete", related=False,
                        primary_narrative="none_unclear", secondary_narratives=[],
                        source_reviewed=True, human_reviewed=False,
                        withhold_reason="full_source_unavailable")
            applied.append(item["id"])
            continue
        if ai_decision is None:
            ai_decision = legacy_feed_exclusion(item, correction, retained_ai_attempt)
        if "relevance" in correction:
            item["relevance"] = correction["relevance"]
        elif "related" in correction:
            item["relevance"] = "related" if correction["related"] else "not_related"
        if "topics" in correction:
            item["topics"] = correction["topics"]
        elif "primary_narrative" in correction:
            item["topics"] = ([correction["primary_narrative"],
                               *correction.get("secondary_narratives", [])]
                              if correction.get("related") else [])
        for key in REVIEW_FIELDS:
            if key in correction and not (public and key in PRIVATE_CHECKPOINT_FIELDS):
                item[key] = correction[key]
        history = correction.get("summary_failure_provenance") or {}
        key = history.get("checkpoint_key", "")
        if (not public and reviewed_hash
                and correction.get("review_origin") == "source_reviewed_agent"
                and history.get("source_sha256") == reviewed_hash
                and history.get("error") == "publisher_english_summary_invalid_length"
                and history.get("previous_checkpoint") == {"pending": True}
                and len(key) == 64 and all(char in "0123456789abcdef" for char in key)
                and item.get("english_summary") == history.get("reviewed_summary")):
            # Restore the inspected pre-repair artifact's provenance after
            # an older collector discarded its completed translation cache.
            # This is private history, not a model retry or label override.
            checkpoint = item.setdefault("translation_checkpoint", {})
            checkpoint.setdefault("source_bound_summary_previous", {}).setdefault(
                key, history["previous_checkpoint"].copy())
            checkpoint.setdefault(key, {"short_english_summary": history["reviewed_summary"]})
        if correction.get("source_repair_only"):
            # Repair access without claiming that the article's classification
            # or editorial copy passed review. A new complete source can enter
            # the repository's normal classifier once, without a blind retry.
            if item.get("classification_status") == "needs_review" and not item.get("relevance"):
                item["classification_status"] = "pending_classification"
                item.pop("classification_error", None)
            applied.append(item["id"])
            continue
        topics = item.get("topics") or []
        source_reviewed = correction.get("review_origin") == "source_reviewed_agent"
        item.update({
            "related": item.get("relevance") == "related",
            "primary_narrative": topics[0] if topics else "none_unclear",
            "secondary_narratives": topics[1:],
            "classification_status": "provisional" if source_reviewed else "human_reviewed",
            "human_reviewed": False if source_reviewed else True,
            "source_reviewed": source_reviewed or bool(item.get("source_reviewed")),
        })
        if resolved_error:
            item.pop("classification_error", None)
            item.pop("classification_diagnostics", None)
            item.pop("translation_checkpoint", None)
        if resolved_revision:
            item.pop("source_revision_pending", None)
            item.pop("source_revision_sha256", None)
        if ai_decision is not None:
            item["ai_announcement"] = ai_decision
            item["ai_announcement_review_version"] = 1
        if repaired_translation is not None:
            item["english_translation"] = repaired_translation
        if translation and "english_translation" in item:
            # Replace a damaged PRIVATE checkpoint without adding full translations
            # to public snapshots which intentionally omit this field.
            item["english_translation"] = translation["english_translation"]
        if correction.get("restores_full_source") and item.get("source_text_sha256") and item.get("full_source_url"):
            item.pop("withhold_reason", None)
        applied.append(item["id"])
    return applied, stale


def project_government_rows(rows, saved, corrections):
    """Revalidate held summaries with their original evidence at the final projection."""
    reviews = {r['id']: r for r in corrections if r.get('rejected_english_summary_only') is True}
    originals = {row['id']: row for row in saved if row.get('id') in reviews}
    result = []
    for row in rows:
        ident = row.get('id')
        projected = public_government_item(row)
        if ident in originals and 'english_summary' not in projected:
            original = originals[ident]
            summary = reviews[ident].get('english_summary')
            # Only carry forward already saved copy. Never fill from a different
            # revision, replace an edit or expose private checkpoint fields.
            if (summary and original.get('english_summary') == summary
                    and row.get('english_summary') in (None, summary)):
                check = copy.deepcopy(original)
                applied, _ = apply_confirmed_corrections([check], [reviews[ident]])
                if applied == [ident]:
                    verified = public_government_item(check)
                    if (verified.get('english_summary') == summary
                            and verified == dict(row, english_summary=summary)):
                        projected = verified
        result.append(projected)
    return result
