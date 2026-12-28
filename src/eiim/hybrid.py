"""War/security framing of retained evidence; no source retrieval in reclassification."""

import argparse
import json
import re
import copy
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path

from . import mnemonic
from .core import ROOT, config, content_country_codes, digest, now
from .language_access import (
    access_records,
    video_access,
    usable_english_transcript,
    publishable_label,
    translated_comment,
    TRANSLATION_VERSION,
    classification_access,
)
from .model_policy import selected_policy
from .reclassification import evidence_input
from .review_sampling import plans_for_store, assignment
from .services import Classifier, Ledger, BudgetExhausted, ClassificationUnavailable
from .storage import Store, ReadSnapshot, record
from .speech_policy import POLICY as SPEECH_EVIDENCE_POLICY, whisper_required

VERSION = "hybrid-framing-1.8"
LEGACY_VERSION = "hybrid-framing-1.7"
COMMENT_VERSION = "hybrid-comments-1.8"
SUPPORTED_VERSIONS = {VERSION, LEGACY_VERSION, "hybrid-framing-1.6", "hybrid-framing-1.5", "hybrid-framing-1.4"}
VIDEO_TRANSCRIPT_CHAR_LIMIT = 12000


def classification_version(batch):
    # Prospective change: a prompt update must not re-key older failed requests.
    return VERSION if whisper_required(batch) else LEGACY_VERSION


def obj(properties):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def enum(name):
    return {"type": "string", "enum": config("hybrid")[name]}


def schema():
    string = {"type": "string"}
    evidence = obj({"quote": string, "source_id": string})
    role = obj(
        {
            "entity": string,
            "entity_code": {
                "type": "string",
                "enum": [c["iso2"] for c in config("countries")["countries"]]
                + ["EU", "OTHER"],
            },
            "role": enum("roles"),
            "evidence": evidence,
            "rationale": string,
        }
    )
    comment = obj(
        {
            "comment_id": string,
            "viewpoint_ids": {"type": "array", "items": string},
            "alignment": enum("alignment"),
            "stance_target": string,
            "response_focus": enum("response_focus"),
            "sentiment": enum("sentiment"),
            "sentiment_target": string,
            "rationale": string,
        }
    )
    viewpoint = obj(
        {
            "viewpoint_id": string,
            "speaker": string,
            "summary": string,
            "target": string,
            "speaker_sentiment": enum("sentiment"),
            "evidence": evidence,
        }
    )
    return obj(
        {
            "relevance": enum("relevance"),
            "topics": {"type": "array", "items": enum("topics")},
            "evidence_status": enum("evidence_status"),
            "evidence": evidence,
            "rationale": string,
            "roles": {"type": "array", "items": role},
            "viewpoint_structure": enum("viewpoint_structure"),
            "viewpoints": {"type": "array", "items": viewpoint},
            "content_reference": obj(
                {
                    "summary": string,
                    "speaker": string,
                    "target": string,
                    "speaker_sentiment": enum("sentiment"),
                    "evidence": evidence,
                }
            ),
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
            "comments": {"type": "array", "items": comment},
            "execution": {
                "type": "array",
                "items": obj(
                    {
                        "category": enum("execution"),
                        "status": enum("execution_status"),
                        "evidence": evidence,
                        "rationale": string,
                    }
                ),
            },
        }
    )


def validate_shape(value, shape):
    """Validate the small strict-schema subset locally as well as at the API."""
    typ = shape["type"]
    if typ == "object":
        if not isinstance(value, dict) or set(value) != set(shape["properties"]):
            raise ValueError("Incorrect result fields")
        for key, child in shape["properties"].items():
            validate_shape(value[key], child)
    elif typ == "array":
        if not isinstance(value, list):
            raise ValueError("Expected array")
        for child in value:
            validate_shape(child, shape["items"])
    elif typ == "string":
        if not isinstance(value, str) or (
            "enum" in shape and value not in shape["enum"]
        ):
            raise ValueError("Invalid label")
    elif typ == "number":
        if type(value) not in (int, float) or not shape.get(
            "minimum", 0
        ) <= value <= shape.get("maximum", 1):
            raise ValueError("Invalid confidence")


def validate_label(value, document):
    value = copy.deepcopy(value)
    validate_shape(value, schema())
    # Study topics and entity security roles are determined by the Monitor
    # relevance gate. Delivery techniques describe how any video communicates
    # and remain independently classifiable even when its subject is out of scope.
    if value["relevance"] != "related":
        value["topics"] = []
        value["roles"] = []
    errors = []
    sections = {s["id"]: s["text"] for s in document["sections"]}

    def evidence(e, required=False, field="evidence", spoken=False):
        if required and not e["quote"].strip():
            errors.append(field + ": a short exact evidence quotation is required")
        if e["quote"] and e["quote"] not in sections.get(e["source_id"], ""):
            # Caption lines often omit punctuation or split a sentence. Resolve
            # formatting-only differences to the actual source substring; never
            # accept paraphrases, reordered words, or omitted negations.
            words = re.findall(r"\w+", e["quote"].casefold())
            found = False
            for key in dict.fromkeys([e["source_id"], "transcript"]):
                source = sections.get(key, "")
                spans = list(re.finditer(r"\w+", source))
                tokens = [m.group().casefold() for m in spans]
                for i in range(len(tokens) - len(words) + 1):
                    if len(words) >= 3 and tokens[i : i + len(words)] == words:
                        e.update(
                            quote=source[
                                spans[i].start() : spans[i + len(words) - 1].end()
                            ],
                            source_id=key,
                        )
                        found = True
                        break
                if found:
                    break
            if not found:
                errors.append(
                    field
                    + ": quotation not found. Replace this field with a SHORT verbatim substring copied from a supplied transcript section and its correct source_id. Do not paraphrase or add/remove words."
                )
        if (spoken and document.get("narrative_evidence_policy") == SPEECH_EVIDENCE_POLICY
                and e["quote"] and not e["source_id"].startswith("transcript")):
            errors.append(field + ": narrative decisions require English transcript evidence, not title or description")

    evidence(value["evidence"], value["relevance"] == "related", spoken=True)
    if value["relevance"] == "related" and not value["topics"]:
        errors.append("Relevant videos require at least one topic")
    if len(value["topics"]) != len(set(value["topics"])):
        errors.append("Return unique topics")
    seen = set()
    for role in value["roles"]:
        evidence(role["evidence"], True, "roles[" + str(len(seen)) + "].evidence", spoken=True)
        key = (role["entity"].casefold(), role["role"])
        if key in seen or not role["entity"].strip() or not role["rationale"].strip():
            errors.append(
                "Return only ONE entry for each entity + role pair, with nonempty entity and rationale. Sovereign governance is not military readiness evidence."
            )
        seen.add(key)
    viewpoints = value["viewpoints"]
    viewpoint_ids = [v["viewpoint_id"] for v in viewpoints]
    if not viewpoints:
        errors.append("Return at least one attributed viewpoint")
    if value["viewpoint_structure"] == "single_viewpoint" and len(viewpoints) != 1:
        errors.append("single_viewpoint requires exactly one viewpoint")
    if value["viewpoint_structure"] == "multiple_viewpoints" and len(viewpoints) < 2:
        errors.append("multiple_viewpoints requires at least two viewpoints")
    if len(viewpoint_ids) != len(set(viewpoint_ids)):
        errors.append("Viewpoint IDs must be unique")
    for index, viewpoint in enumerate(viewpoints):
        if (
            not re.fullmatch(
                r"[a-z0-9][a-z0-9_-]{0,31}", viewpoint["viewpoint_id"]
            )
            or not all(
                viewpoint[k].strip() for k in ["speaker", "summary", "target"]
            )
        ):
            errors.append(
                f"viewpoints[{index}] requires a stable lowercase ID, speaker, proposition and target"
            )
        evidence(viewpoint["evidence"], True, f"viewpoints[{index}].evidence", spoken=True)
    reference = value["content_reference"]
    reference_requirements = {
        "summary": "a concise proposition grounded in the supplied transcript",
        "speaker": "the attributed speaker, or narrator/unidentified when not identified",
        "target": "the described/evaluated topic, or unspecified when genuinely unknown",
    }
    for field, requirement in reference_requirements.items():
        if not reference[field].strip():
            errors.append(
                f"content_reference.{field} is empty: return {requirement}. "
                "This field is required even for not_related or unclear videos. "
                "For single_viewpoint, copy the corresponding field from viewpoints[0]."
            )
    evidence(reference["evidence"], True, "content_reference.evidence", spoken=True)
    ids = [c["comment_id"] for c in value["comments"]]
    expected = [c["comment_id"] for c in document["comments"]]
    if len(ids) != len(set(ids)) or set(ids) != set(expected):
        errors.append("Return each supplied comment ID exactly once")
    try:
        validate_comment_targets(value["comments"], viewpoint_ids)
    except ValueError as error:
        errors.append(str(error))
    ex = value["execution"]
    if len(ex) != len(config("hybrid")["execution"]) or {
        x["category"] for x in ex
    } != set(config("hybrid")["execution"]):
        errors.append("Return each configured execution category exactly once")
    for x in ex:
        if x["status"] == "present":
            evidence(x["evidence"], True, "execution." + x["category"] + ".evidence")
            if not x["evidence"]["source_id"].startswith("transcript"):
                errors.append("Execution requires transcript evidence")
        mnemonic.guard(x, document)
    if errors:
        raise ValueError("Validation issues: " + " | ".join(errors))
    return value


def repair_evidence_options(document, parsed):
    """Retrieve short original caption excerpts for a failed model citation.

    This offers source text to a retry; it never repairs or accepts a quotation
    automatically. The complete result must still pass strict validation.
    """
    quotes = []

    def walk(value):
        if isinstance(value, dict):
            if isinstance(value.get("quote"), str) and value["quote"].strip():
                quotes.append(value["quote"])
            for child in value.values():
                walk(child)
        elif isinstance(value, list):
            for child in value:
                walk(child)

    walk(parsed)
    sections = [
        s for s in document.get("sections", []) if s["id"].startswith("transcript:")
    ]
    selected = {}
    for quote in quotes[:16]:
        words = set(re.findall(r"\w+", quote.casefold()))
        if not words:
            continue
        ranked = sorted(
            sections,
            key=lambda s: len(words & set(re.findall(r"\w+", s["text"].casefold()))),
            reverse=True,
        )
        for section in ranked[:2]:
            selected[section["id"]] = {
                "source_id": section["id"],
                "text": section["text"][:600],
            }
    return list(selected.values())[:16]


def video_schema(document=None):
    shape = schema()
    shape["properties"]["comments"].update(minItems=0, maxItems=0)
    if document is not None:
        source_ids = [s["id"] for s in document.get("sections", []) if s.get("text", "").strip()
                      and (document.get("narrative_evidence_policy") != SPEECH_EVIDENCE_POLICY
                           or s["id"].startswith("transcript"))
                      and (s["id"] != "transcript" or not any(
                          x["id"].startswith("transcript:") for x in document.get("sections", [])))]
        if len(source_ids) != len(set(source_ids)):
            raise ValueError("Duplicate video evidence source IDs")

        def select_sources(node):
            if isinstance(node, dict):
                properties = node.get("properties", {})
                if set(properties) == {"quote", "source_id"}:
                    del properties["quote"]
                    node["required"] = ["source_id"]
                    properties["source_id"] = {"type": "string"}
                    # Five evidence positions share these choices. Bound repeated
                    # enums; the local resolver always rejects nonexistent IDs.
                    if len(source_ids) <= 100:
                        properties["source_id"]["enum"] = ["", *source_ids]
                for child in node.values():
                    select_sources(child)
            elif isinstance(node, list):
                for child in node:
                    select_sources(child)

        select_sources(shape)
    return shape


def materialize_video_evidence(value, document):
    """Resolve selected IDs to literal input text, never accept generated quotes.

    This is citation materialization, not a semantic review: the selected section
    must still support its associated proposition, and all label guards apply.
    Legacy quotation-bearing results remain subject to exact-quote validation.
    """
    value = copy.deepcopy(value)
    sections = {s["id"]: s["text"] for s in document.get("sections", [])}
    if len(sections) != len(document.get("sections", [])):
        raise ValueError("Duplicate video evidence source IDs")

    def resolve(node):
        if isinstance(node, dict):
            if set(node) == {"source_id"}:
                ident = node["source_id"]
                if ident and ident not in sections:
                    raise ValueError("Unknown video evidence source ID")
                if ident == "transcript" and any(key.startswith("transcript:") for key in sections):
                    raise ValueError("Select a specific transcript section for video evidence")
                node["quote"] = sections.get(ident, "")
            for child in list(node.values()):
                resolve(child)
        elif isinstance(node, list):
            for child in node:
                resolve(child)

    resolve(value)
    return value


def video_input(document):
    # Keep unusually long speech from crowding the strict result fields out of
    # the model context. The retained evidence remains complete for review and
    # comment coding; this video stage receives a bounded, verbatim prefix and
    # validates every quotation against that same bounded document.
    source_sections = document.get("sections", [])
    metadata = [
        copy.deepcopy(s)
        for s in source_sections
        if not s["id"].startswith("transcript")
    ]
    transcript_sections = [
        copy.deepcopy(s)
        for s in source_sections
        if s["id"].startswith("transcript:")
    ]
    selected = []
    used = 0
    for section in transcript_sections:
        text = section.get("text", "")
        if selected and used + len(text) > VIDEO_TRANSCRIPT_CHAR_LIMIT:
            break
        selected.append(section)
        used += len(text)
        if used >= VIDEO_TRANSCRIPT_CHAR_LIMIT:
            break
    sections = metadata + selected
    if selected:
        sections.append(
            {"id": "transcript", "text": " ".join(s["text"] for s in selected)}
        )
    elif not transcript_sections:
        sections.extend(
            copy.deepcopy(s) for s in source_sections if s["id"] == "transcript"
        )
    compacted = len(selected) < len(transcript_sections)

    # Examples teach coding; their comments are never current source evidence.
    return dict(document, sections=sections,
        transcript_truncated=document.get("transcript_truncated", False) or compacted,
        transcript_segments_included=len(selected),
        comments=[], calibration_examples={
        "videos": document.get("calibration_examples", {}).get("videos", []),
        "comments": [],
    })


def comment_schema(ids=None):
    shape = obj({"comments": schema()["properties"]["comments"]})
    if ids is not None:
        shape["properties"]["comments"]["items"]["properties"]["comment_id"] = {
            "type": "string",
            "enum": list(ids),
        }
        shape["properties"]["comments"].update(minItems=len(ids), maxItems=len(ids))
    return shape


def validate_comment_targets(comments, viewpoint_ids=None):
    known = set(viewpoint_ids or [])
    for c in comments:
        selected = c.get("viewpoint_ids")
        if (
            not isinstance(selected, list)
            or len(selected) != len(set(selected))
            or any(
                not isinstance(v, str) or not v or (known and v not in known)
                for v in selected
            )
        ):
            raise ValueError("Comments must reference unique known viewpoint IDs")
        if c["response_focus"] in {"speaker", "presentation", "unrelated"} and c[
            "alignment"
        ] in {"supports", "opposes", "mixed"}:
            raise ValueError(
                "Speaker/presentation-only reactions do not establish main-message alignment; use no_position, unrelated or unclear. Use mixed focus if the main message is also addressed."
            )
        if not c["rationale"].strip():
            raise ValueError("Comment rationale required")
        if (
            c["alignment"] in {"supports", "opposes", "mixed"}
            and not c["stance_target"].strip()
        ):
            raise ValueError(
                "Comment stance requires an explicit target in the video content"
            )
        if c["alignment"] in {"supports", "opposes", "mixed"} and not selected:
            raise ValueError(
                "Comment stance requires at least one attributed viewpoint"
            )


def validate_comments(value, document):
    validate_shape(value, comment_schema())
    actual = [c["comment_id"] for c in value["comments"]]
    expected = [c["comment_id"] for c in document["comments"]]
    if len(set(actual)) != len(actual) or set(actual) != set(expected):
        raise ValueError(
            "Return EXACTLY these comment IDs, once each: " + json.dumps(expected)
        )
    # Older saved review fixtures and retained 1.4 rows have only the aggregate
    # content_reference.  Current 1.5 classification input always supplies
    # viewpoints, where IDs can and should be checked against that closed set.
    validate_comment_targets(
        value["comments"],
        [v["viewpoint_id"] for v in document.get("viewpoints", [])],
    )
    return value


def classify_comment_batch(classifier, comment_input, prompt):
    """Classify a small comment batch, isolating persistent batch-shape failures.

    Structured output constrains every returned ID to the requested set, but it
    cannot require each enum value exactly once. If bounded repair still
    duplicates or omits IDs, retry the same evidence one comment at a time so a
    malformed sibling cannot prevent valid comments from being saved.
    """
    ids = [c["comment_id"] for c in comment_input["comments"]]
    if len(set(ids)) != len(ids):
        raise ValueError("Input comment IDs must be unique")

    def request_batch(source):
        # Stable per-position IDs let the output schema and shared video prefix
        # be reused across batches. Real IDs are restored before persistence.
        aliases = {f"comment_{i}": c["comment_id"] for i, c in enumerate(source["comments"])}
        aliased = dict(source, comments=[
            dict(c, comment_id=f"comment_{i}") for i, c in enumerate(source["comments"])
        ])
        result = classifier.request(
            json.dumps(aliased, ensure_ascii=False), prompt,
            comment_schema(list(aliases)), "hybrid_comments",
        )
        parsed = validate_comments(result["parsed"], aliased)
        restored = [{**c, "comment_id": aliases[c["comment_id"]]} for c in parsed["comments"]]
        return validate_comments({"comments": restored}, source)["comments"], result["model_version"]

    try:
        comments, model = request_batch(comment_input)
        return comments, [model]
    except ClassificationUnavailable:
        if len(ids) <= 1:
            raise

    comments = []
    models = []
    for comment in comment_input["comments"]:
        single_input = dict(comment_input, comments=[comment])
        classified, model = request_batch(single_input)
        comments.extend(classified)
        models.append(model)
    return comments, models


def retained_inputs(store, batch):
    runs = [r for r in store.read("pipeline_runs", batch) if not r.get("purged_at")]
    access = access_records(runs)
    candidates = {
        r["video_id"]: r["payload"]
        for r in store.read("candidate_videos", batch)
        if not r.get("purged_at")
    }
    videos = {}
    for row in store.read("sampled_videos", batch):
        vid = row["video_id"]
        if (
            row.get("purged_at")
            or not row["payload"].get("selected_for_sample")
            or vid not in candidates
        ):
            continue
        source = {**row["payload"], **candidates[vid], "video_id": vid}
        snapshots = [
            r["payload"] for r in runs if r["payload"].get("engagement_video_id") == vid
        ]
        if snapshots:
            source["engagement_snapshot"] = max(
                snapshots, key=lambda p: p["captured_at"]
            )
        language = classification_access(batch, video_access(source, batch, access))
        source["countries"] = content_country_codes(
            source.get("title", ""), source.get("description", ""),
            transcript=language.get("transcript_english", []),
        )
        if usable_english_transcript(language):
            videos[vid] = (source, language)
    comments = [
        r["payload"]
        for r in store.read("comments", batch)
        if not r.get("purged_at") and r["video_id"] in videos
        and (r["payload"].get("text_original") or "").strip()
    ]
    translations = {
        r["payload"]["comment_translation_id"]: r["payload"]
        for r in sorted(runs, key=lambda r: r["payload"].get("translated_at", ""))
        if r["payload"].get("comment_translation_id")
    }
    return videos, comments, translations, runs


def labels(store, batch=None):
    rows = store.read("pipeline_runs", batch)
    cache = None

    def transcripts():
        nonlocal cache
        if cache is None:
            cache = access_records(rows)
        return cache

    return [
        mnemonic.project(r, transcripts)
        for r in rows
        if not r.get("purged_at")
        and r["payload"].get("hybrid_version") in SUPPORTED_VERSIONS
        and "label" in r["payload"]
    ]


def reclassify(store, batch, classifier=None, video_ids=None):
    batches = store.read("weekly_batches", batch)
    if not batches:
        raise ValueError("Unknown retained batch")
    stamp = batches[0].get("created_at") or batches[0]["payload"].get(
        "collection_timestamp"
    )
    if stamp and datetime.fromisoformat(stamp.replace("Z", "+00:00")) < datetime.now(
        timezone.utc
    ) - timedelta(days=30):
        raise ValueError("Retained batch has expired")
    videos, comments, translations, runs = retained_inputs(store, batch)
    if video_ids is not None:
        video_ids = tuple(video_ids)
        if not video_ids or len(video_ids) != len(set(video_ids)):
            raise ValueError("Targeted classification requires distinct video IDs")
        missing = set(video_ids) - set(videos)
        if missing:
            raise ValueError("Targeted videos lack retained usable English text: " + ", ".join(sorted(missing)))
    classifier = classifier or Classifier(store, batch, Ledger(store, batch))
    version = classification_version(batch)
    classifier.cfg = {
        **classifier.cfg,
        "classifier_version": version + "-" + selected_policy()["model"],
        "prompt_version": version,
    }
    prompt = (ROOT / "prompts" / (version + ".txt")).read_text()
    done = {r["id"] for r in runs}
    errors = []
    status = "complete"
    from .calibration import current_reviews, calibration_examples

    reviewed = current_reviews(store, batch)
    # Human examples stay fixed within this run. Avoid downloading thousands of
    # retained pipeline records repeatedly for every source being classified.
    calibration_store = ReadSnapshot(store)
    completed = {r["video_id"]: r for r in latest_labels(labels(store, batch))}
    for vid, (source, language) in sorted(videos.items()):
        if video_ids is not None and vid not in video_ids:
            continue
        existing = completed.get(vid)
        if existing and not publishable_label(existing):
            # An old label based on rejected or truncated evidence must be
            # replaced after a newly usable transcript arrives.
            existing = None
        selected = sorted(
            [c for c in comments if c["video_id"] == vid], key=lambda c: c["comment_id"]
        )
        existing_comment_ids = {
            c["comment_id"] for c in existing["payload"]["label"].get("comments", [])
        } if existing else set()
        current_comment_ids = {c["comment_id"] for c in selected}
        if existing and any(key[0] == existing["id"] for key in reviewed):
            continue  # A completed human decision always keeps precedence.
        if existing and existing_comment_ids == current_comment_ids:
            continue  # Only missing labels or newly retained comments need work.
        # All existing translations are reused. Missing translations use retained
        # text only; this never calls YouTube or retrieves captions/comments.
        try:
            for comment in selected:
                cid = comment["comment_id"]
                if (
                    translations.get(cid, {}).get("translation_version")
                    != TRANSLATION_VERSION
                ):
                    translated = translated_comment(comment, classifier)
                    store.write(
                        batch,
                        [
                            record(
                                "pipeline_runs",
                                batch,
                                batch
                                + ":translation-en:"
                                + TRANSLATION_VERSION
                                + ":"
                                + cid,
                                translated,
                                vid,
                            )
                        ],
                    )
                    translations[cid] = translated
            document = evidence_input(source, language)
            if version == VERSION:
                document["narrative_evidence_policy"] = SPEECH_EVIDENCE_POLICY
            # Explicit reviewer observations remain attributed source evidence,
            # separate from AI suggestions and from complete human label reviews.
            feedback = sorted(
                [
                    r
                    for r in runs
                    if not r.get("purged_at")
                    and r["payload"].get("reviewer_context_video_id") == vid
                ],
                key=lambda r: r["payload"].get("recorded_at", ""),
            )
            if feedback:
                note = feedback[-1]["payload"]
                document["reviewer_context"] = {
                    "reviewer": note["reviewer"],
                    "observation": note["observation"],
                    "basis": note["basis"],
                }

            document["calibration_examples"] = calibration_examples(
                calibration_store, exclude_video_id=vid
            )
            document["entity_codes"] = {
                c["country_name"]: c["iso2"] for c in config("countries")["countries"]
            }
            document["comments"] = [
                {
                    "comment_id": c["comment_id"],
                    "text_english": translations[c["comment_id"]]["text_english"],
                }
                for c in selected
            ]
            ident = (
                batch
                + ":hybrid:"
                + version
                + ":"
                + vid
                + ":"
                + digest(
                    [
                        document,
                        classifier.cfg,
                        prompt,
                        (ROOT / "prompts" / (COMMENT_VERSION + ".txt")).read_text(),
                        TRANSLATION_VERSION,
                    ]
                )[:20]
            )
            if ident in done:
                continue
            video_document = video_input(document)
            result = classifier.request(
                json.dumps(video_document, ensure_ascii=False),
                prompt + "\nVIDEO-ONLY STAGE. Return comments=[] exactly. Classify only the current video sections. Calibration examples are separate historical examples, never current comments or current evidence. CITATION FORMAT: return only the supplied source_id for each evidence object, with no quote field. The runtime copies that exact section verbatim. Select only a section supporting the associated claim; an empty ID is allowed only where evidence is optional.\n",
                video_schema(video_document),
                "hybrid",
            )
            label = validate_label(result["parsed"], video_document)
            all_comments = []
            comment_models = []
            for offset in range(0, len(document["comments"]), 5):
                comment_input = {
                    "calibration_examples": document["calibration_examples"][
                        "comments"
                    ],
                    "viewpoint_structure": label["viewpoint_structure"],
                    "viewpoints": label["viewpoints"],
                    "content_reference": label["content_reference"],
                    "reviewer_context": document.get("reviewer_context"),
                    "sections": document["sections"],
                    "transcript_truncated": document["transcript_truncated"],
                    "comments": document["comments"][offset : offset + 5],
                }
                classified_comments, models = classify_comment_batch(
                    classifier,
                    comment_input,
                    (ROOT / "prompts" / (COMMENT_VERSION + ".txt")).read_text(),
                )
                all_comments.extend(classified_comments)
                comment_models.extend(models)
            label["comments"] = all_comments
            label = validate_label(label, document)
            payload = {
                "hybrid_version": version,
                "mnemonic_policy": mnemonic.POLICY,
                "narrative_evidence_policy": document.get("narrative_evidence_policy"),
                "video_id": vid,
                "label": label,
                "evidence_scope": document["scope"],
                "transcript_truncated": document["transcript_truncated"],
                "input_hash": digest(document),
                "source_language": language["original_language"],
                "model_name": result["model_name"],
                "model_version": result["model_version"],
                "classified_at": result["classification_timestamp"],
                "human_validated": False,
                "comment_models": sorted(set(comment_models)),
                "pipeline_method": "video_then_comment_batches_v2",
                "reviewer_context": document.get("reviewer_context"),
            }
            store.write(batch, [record("pipeline_runs", batch, ident, payload, vid)])
            done.add(ident)
            print(
                json.dumps({"completed_video": vid, "comments": len(selected)}),
                flush=True,
            )
        except BudgetExhausted:
            status = "pending_budget"
            break
        except (ClassificationUnavailable, ValueError) as error:
            errors.append(
                {
                    "video_id": vid,
                    "error_type": type(error).__name__,
                    "reason": str(error),
                }
            )
    current = [r for r in latest_labels(labels(store, batch))
               if r["video_id"] in videos and publishable_label(r)]
    current_ids = {r["video_id"] for r in current}
    if video_ids is not None and status == "complete":
        for vid in video_ids:
            if vid not in current_ids:
                errors.append({"video_id": vid, "error_type": "ClassificationIncomplete",
                               "reason": "No validated saved label for requested video"})
    coverage = caption_coverage(store, batch)
    classification_status = status if not errors else "partial"
    overall_status = classification_status
    if classification_status == "complete" and coverage["awaiting_transcripts"]:
        overall_status = "awaiting_transcripts"
    report = {
        "hybrid_report": VERSION,
        "batch": batch,
        "status": overall_status,
        "classification_status": classification_status,
        "coverage": coverage,
        "human_review_required_for_classification": False,
        "eligible_videos": len(videos),
        "classified_videos": len(current),
        "retained_comments": len(comments),
        "classified_comments": sum(
            len(r["payload"]["label"]["comments"]) for r in current
        ),
        "failures": errors,
        "new_source_collection": False,
        "at": now(),
    }
    if video_ids is not None:
        report["targeted_video_ids"] = list(video_ids)
        report["targeted_classified"] = sum(vid in current_ids for vid in video_ids)
    store.write(
        batch,
        [
            record(
                "pipeline_runs",
                batch,
                batch + ":hybrid-report:" + digest(report),
                report,
            )
        ],
    )
    return report


def latest_labels(rows):
    latest = {}
    # Comment-enriched retries retain the video's original classification time.
    # Break those ties by insertion time so the completed comment record wins.
    # MemoryStore rows lack created_at, and stable sorting keeps append order.
    for row in sorted(
        rows,
        key=lambda r: (
            r["payload"]["classified_at"],
            r.get("created_at", ""),
        ),
    ):
        latest[(row["batch_id"], row["video_id"])] = row
    return list(latest.values())


def collect_week(store):
    """The scheduled collector now feeds the new lens, never the retired SFI."""
    from .pipeline import Pipeline
    from .services import YouTube, LocalModel

    pipe = Pipeline(store)
    existing = store.read("weekly_batches", pipe.id)
    batch = (
        existing[0]
        if existing
        else store.batch(
            pipe.window, digest({"study": VERSION, "sampling": config("sampling")})
        )
    )
    pipe.window = batch["payload"]
    done = batch["completed_stages"]
    pipe.yt = YouTube(store, pipe.id, pipe.ledger)
    pipe.local = LocalModel(pipe.ledger)
    pipe.classifier = Classifier(store, pipe.id, pipe.ledger)
    if "discovery_complete" not in done:
        pipe.discovery()
    if "sampling_complete" not in done:
        pipe.sampling()
    pipe.prepare_english_access()
    retrieve_retained_captions(store, pipe.id)
    # Only transcript-eligible sources enter the new comment pool.
    eligible = set(retained_inputs(store, pipe.id)[0])
    pipe.active_samples = lambda: [
        s
        for s in pipe.values("sampled_videos")
        if s.get("selected_for_sample") and s["video_id"] in eligible
    ]
    # Text recovery can make new sources eligible after an earlier comment pass.
    # Trust per-video outcomes, including no-comments outcomes, rather than the
    # historical batch stage bit. Repeated passes do not refetch saved pools.
    pipe.comments(refresh_policy=True, mark_complete="comments_complete" not in done)
    return reclassify(store, pipe.id, pipe.classifier)


def caption_coverage(store, batch):
    """Report the entire sample separately from the transcript-eligible subset."""
    from .language_access import caption_state

    sampled = {r["video_id"] for r in store.read("sampled_videos", batch)
               if not r.get("purged_at") and r["payload"].get("selected_for_sample")}
    sources = {r["video_id"]: r["payload"] for r in store.read("candidate_videos", batch)
               if not r.get("purged_at")}
    accesses = access_records(store.read("pipeline_runs", batch))
    counts = Counter(caption_state(classification_access(batch, video_access(dict(sources.get(vid, {}), video_id=vid), batch, accesses)))
                     for vid in sampled)
    return {"sampled_videos": len(sampled), "saved_transcripts": counts["saved"],
            "awaiting_transcripts": len(sampled) - counts["saved"],
            "retrieval_blocked": counts["blocked"], "english_unavailable": counts["unavailable"],
            "unverified": counts["unverified"]}


def retrieve_retained_captions(store, batch, audio=None):
    """Attempt public English captions for frozen sources only; never discover videos."""
    from .language_access import EnglishCaptionAccess

    access = access_records(store.read("pipeline_runs", batch))
    sampled = {
        r["video_id"]
        for r in store.read("sampled_videos", batch)
        if not r.get("purged_at") and r["payload"].get("selected_for_sample")
    }
    from .caption_provider import SupadataCaptions
    from .audio_transcripts import AudioTranscripts

    reader = EnglishCaptionAccess()
    fallback = None if whisper_required(batch) else SupadataCaptions.from_environment(store, batch)
    audio = audio or AudioTranscripts.from_environment()
    retrieved = 0
    attempted = 0
    # Untouched sources first; failed sources cannot monopolise every daily run.
    candidates = sorted(store.read("candidate_videos", batch), key=lambda r: (
        access.get((batch, r["video_id"]), {}).get("audio_attempted_at", ""), r["id"]))
    for row in candidates:
        if row.get("purged_at") or row["video_id"] not in sampled:
            continue
        source = dict(row["payload"], video_id=row["video_id"])
        old = video_access(source, batch, access)
        if usable_english_transcript(old):
            continue
        result = reader.check(source, retrieve_english_audio=True)
        attempted += 1
        if not result.get("transcript_english") and fallback:
            recovered = fallback.check(source)
            if recovered is not None:
                recovered["direct_failure_reason"] = result.get("failure_reason")
                result = recovered
        if not result.get("transcript_english") and audio:
            previous_attempt = old.get("audio_attempted_at")
            from .youtube_session import cookie_file
            new_session = bool(cookie_file()) and not old.get('audio_authenticated')
            due = new_session or not previous_attempt or datetime.fromisoformat(previous_attempt) < datetime.now(timezone.utc) - timedelta(hours=24)
            if due:
                recovered = audio.check(source)
                if recovered is not None:
                    recovered["direct_failure_reason"] = result.get("failure_reason")
                    result = recovered
                    print(json.dumps({"audio_recovery": audio.report()}), flush=True)
            elif previous_attempt:
                result["audio_attempted_at"] = previous_attempt
                result["audio_authenticated"] = old.get("audio_authenticated", False)
        # Keep previously known original-language metadata if a track lookup fails.
        if (
            result.get("original_language") == "und"
            and old.get("original_language") != "und"
        ):
            result.update(
                original_language=old["original_language"],
                language_basis=old.get("language_basis", "previous_caption_check"),
            )
        store.write(
            batch,
            [
                record(
                    "pipeline_runs",
                    batch,
                    batch + ":hybrid-caption:" + digest([row["video_id"], result]),
                    result,
                    row["video_id"],
                )
            ],
        )
        retrieved += usable_english_transcript(classification_access(batch, result))
        if reader.blocked and (not fallback or fallback.stopped) and (not audio or audio.stopped):
            break
    report = {"new_saved_transcripts": retrieved, "attempted_videos": attempted,
            "direct_reader_blocked": reader.blocked,
            "fallback": fallback.report() if fallback else {"configured": False},
            "audio": audio.report() if audio else {"configured": False},
            "coverage": caption_coverage(store, batch)}
    payload = {"caption_recovery_report": report, "checked_at": now()}
    store.write(batch, [record("pipeline_runs", batch, batch + ":caption-health:" + digest(payload), payload)])
    return report


def refresh_engagement(store, batch, youtube=None):
    """Refresh counters only for existing transcript-eligible videos."""
    from .services import YouTube

    ids = sorted(retained_inputs(store, batch)[0])
    youtube = youtube or YouTube(store, batch, Ledger(store, batch))
    captured = now()
    refreshed = 0
    for offset in range(0, len(ids), 50):
        response = youtube.get(
            "videos",
            part="statistics",
            id=",".join(ids[offset : offset + 50]),
            cache_scope="engagement:" + captured,
        )
        for item in response.get("items", []):
            vid = item["id"]
            if vid not in ids or not isinstance(item.get("statistics"), dict):
                continue
            payload = {
                "engagement_video_id": vid,
                "captured_at": captured,
                "statistics": item["statistics"],
            }
            store.write(
                batch,
                [
                    record(
                        "pipeline_runs",
                        batch,
                        batch + ":engagement:" + digest(payload),
                        payload,
                        vid,
                    )
                ],
            )
            refreshed += 1
    return {"refreshed_engagement_videos": refreshed, "new_source_collection": False}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch")
    parser.add_argument("--collect", action="store_true")
    parser.add_argument("--retrieve-captions", action="store_true")
    parser.add_argument("--refresh-engagement", action="store_true")
    parser.add_argument("--all-retained", action="store_true", help="Resume every unpurged retained batch, newest first")
    parser.add_argument("--video-ids", help="Comma-separated saved video IDs to classify; requires --batch")
    args = parser.parse_args()
    target_ids = None
    if args.video_ids is not None:
        if not args.batch or args.collect or args.retrieve_captions or args.refresh_engagement or args.all_retained:
            parser.error("--video-ids requires --batch and saved-text classification only")
        target_ids = args.video_ids.split(",")
        if any(not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid) for vid in target_ids):
            parser.error("--video-ids must contain comma-separated 11-character video IDs")
        if len(target_ids) != len(set(target_ids)):
            parser.error("--video-ids must not repeat a video ID")
    store = Store()
    if args.collect:
        report = collect_week(store)
    else:
        from .audio_transcripts import AudioTranscripts
        audio = AudioTranscripts.from_environment()
        batches = sorted((r["id"] for r in store.read("weekly_batches")), reverse=True)
        batches = [args.batch] if args.batch else (batches if args.all_retained else batches[:1])
        reports = []
        for batch in batches:
            if not any(not r.get("purged_at") and r["payload"].get("selected_for_sample") for r in store.read("sampled_videos", batch)):
                continue
            if args.retrieve_captions:
                print(json.dumps(retrieve_retained_captions(store, batch, audio)), flush=True)
            if args.refresh_engagement:
                print(json.dumps(refresh_engagement(store, batch)), flush=True)
            report = reclassify(store, batch, video_ids=target_ids)
            reports.append(report)
            print(json.dumps(report, indent=2), flush=True)
        # Saved-text classification can finish while acquisition is still pending.
        # Retrieval runs must continue to report incomplete acquisition as such.
        status_field = "status" if args.retrieve_captions else "classification_status"
        if any(r.get(status_field) != "complete" or r.get("failures") for r in reports):
            raise SystemExit(1)
        return
    print(json.dumps(report, indent=2))
    # GitHub-hosted YouTube access can be blocked even with a cookie file.
    # A frozen sample with no text is an incomplete acquisition handoff, not a
    # failed collection. Keep it visible without sending a false failure alert.
    # Actual classification failures and budget stops still fail the workflow.
    coverage = report.get('coverage') or {}
    if coverage.get('sampled_videos', 0) > 0 and coverage.get('saved_transcripts') == 0:
        print('::warning::The weekly sample was saved, but zero sources have usable English text. Local recovery and classification are still pending.')
    if report.get("classification_status") != "complete" or report.get("failures"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
