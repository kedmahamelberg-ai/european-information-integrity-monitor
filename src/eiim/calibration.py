"""Auditable schema projection and retained human examples; never model training."""

import copy
from datetime import datetime, timezone, timedelta
from .core import digest
from .storage import record


def retained_batch_ids(store, batch=None):
    """Return only recent retained batches without reading large tables globally."""
    if batch:
        return [batch]
    cutoff = datetime.now(timezone.utc) - timedelta(days=30)
    retained = []
    for row in store.read("weekly_batches"):
        stamp = row.get("created_at") or row.get("payload", {}).get(
            "collection_timestamp"
        )
        if stamp:
            try:
                if datetime.fromisoformat(stamp.replace("Z", "+00:00")) < cutoff:
                    continue
            except ValueError:
                continue
        retained.append(row["id"])
    return sorted(retained)


def project_four_categories(store, batch):
    """Remove one retired field, preserving every other human decision verbatim."""
    from .hybrid import latest_labels, retained_inputs
    from .hybrid_review import validate_review

    projection_version = "hybrid-framing-1.4"
    eligible = retained_inputs(store, batch)[0]
    originals = latest_labels(
        [
            r
            for r in store.read("pipeline_runs", batch)
            if not r.get("purged_at")
            and r["payload"].get("hybrid_version") == "hybrid-framing-1.3"
            and "label" in r["payload"]
            and r["video_id"] in eligible
        ]
    )
    existing = {r["id"] for r in store.read("pipeline_runs", batch)}
    pending, projected = [], {}
    for old in originals:
        ident = batch + ":schema-1.4:" + digest([old["id"], old["payload_hash"]])
        p = copy.deepcopy(old["payload"])
        p["hybrid_version"] = projection_version
        p["label"]["execution"] = [
            e for e in p["label"]["execution"] if e["category"] != "imagery_visual"
        ]
        p["schema_projection"] = {
            "from_record": old["id"],
            "from_hash": old["payload_hash"],
            "removed_field": "execution:imagery_visual",
            "rule": "drop-imagery-only-v1",
        }
        new = record("pipeline_runs", batch, ident, p, old["video_id"])
        projected[old["id"]] = (old, new["record"])
        if ident not in existing:
            pending.append(new)
    migrated = 0
    for review in store.read("human_validation", batch):
        p = review["payload"]
        pair = projected.get(p.get("queue_record_id"))
        if review.get("purged_at") or p.get("review_status") != "complete" or not pair:
            continue
        old, new = pair
        validate_review(p, old)
        q = copy.deepcopy(p)
        q.update(
            version=projection_version,
            hybrid_version=projection_version,
            queue_record_id=new["id"],
            queue_hash=new["payload_hash"],
        )
        q["human_label"].pop("execution:imagery_visual", None)
        q["decisions"].pop("execution:imagery_visual", None)
        q["schema_projection"] = {
            "from_review": review["id"],
            "from_hash": review["payload_hash"],
            "rule": "drop-imagery-only-v1",
            "original_version": p["version"],
        }
        validate_review(q, new)
        pending.append(
            record(
                "human_validation",
                batch,
                "hybrid-review:" + digest(q),
                q,
                new["video_id"],
            )
        )
        migrated += 1
    if pending:
        store.write(batch, pending)
    return {
        "projected_videos": len(projected),
        "preserved_reviews": migrated,
        "new_model_calls": 0,
    }


def current_reviews(store, batch=None):
    from .hybrid import labels, latest_labels
    from .hybrid_review import validate_review

    batches = retained_batch_ids(store, batch)
    rows = [r for batch_id in batches for r in labels(store, batch_id)]
    known = {r["id"]: r for r in rows}
    latest = {(r["batch_id"], r["video_id"]): r for r in latest_labels(rows)}
    out = {}
    for r in sorted(
        [
            row
            for batch_id in batches
            for row in store.read("human_validation", batch_id)
        ],
        # Corrected exports intentionally preserve the original review time.
        # Break that tie with insertion time so the later imported correction
        # wins deterministically, then use the immutable id for stable ordering.
        key=lambda r: (
            r["payload"].get("reviewed_at", ""),
            r.get("created_at", ""),
            r.get("id", ""),
        ),
    ):
        p = r["payload"]
        source = known.get(p.get("queue_record_id"))
        if r.get("purged_at") or p.get("review_status") != "complete" or not source:
            continue
        try:
            validate_review(p, source)
        except (ValueError, KeyError, TypeError):
            continue
        current = latest[(source["batch_id"], source["video_id"])]
        if source["id"] != current["id"]:
            # A comment-only enrichment creates a new immutable row after a
            # review packet was exported. Retain a reviewed video only when
            # every video label and its evidence context stayed unchanged.
            # Comment reviews remain bound to their original exact source.
            if p.get("comment_id") is not None or any(
                source["payload"].get(field) != current["payload"].get(field)
                for field in (
                    "hybrid_version", "classified_at", "model_version",
                    "evidence_scope", "transcript_truncated", "source_language",
                    "reviewer_context",
                )
            ) or {
                k: v for k, v in source["payload"]["label"].items()
                if k != "comments"
            } != {
                k: v for k, v in current["payload"]["label"].items()
                if k != "comments"
            }:
                continue
        out[(current["id"], p.get("comment_id"))] = p
    return out


def _review_disagreements(review):
    return sum(value == "disagree" for value in review["decisions"].values())


def _balanced_reviews(validated, known, *, comments, limit):
    """Prioritize corrections while retaining cross-batch calibration coverage."""
    pool = [
        review
        for review in validated.values()
        if bool(review.get("comment_id")) == comments
        and review.get("queue_record_id") in known
    ]
    key = lambda review: (
        _review_disagreements(review),
        review.get("reviewed_at", ""),
        review.get("queue_record_id", ""),
        review.get("comment_id") or "",
    )
    ranked = sorted(pool, key=key, reverse=True)
    leaders = {}
    for review in ranked:
        if not _review_disagreements(review):
            continue
        batch = known[review["queue_record_id"]]["batch_id"]
        leaders.setdefault(batch, review)
    selected = [leaders[batch] for batch in sorted(leaders, reverse=True)][:limit]
    selected_ids = {id(review) for review in selected}
    selected.extend(review for review in ranked if id(review) not in selected_ids)
    return selected


def calibration_examples(store, exclude_video_id=None):
    """Bounded private examples from validated retained reviews, excluding self."""
    from .hybrid import labels, retained_inputs
    from .language_access import publishable_label

    known = {
        r["id"]: r
        for batch_id in retained_batch_ids(store)
        for r in labels(store, batch_id)
        if publishable_label(r)
    }
    examples = {"videos": [], "comments": []}
    cache = {}
    validated = current_reviews(store)
    reviews = _balanced_reviews(validated, known, comments=False, limit=4)
    reviews += _balanced_reviews(validated, known, comments=True, limit=6)
    for p in reviews:
        row = known[p["queue_record_id"]]
        if row["video_id"] == exclude_video_id:
            continue
        batch = row["batch_id"]
        if batch not in cache:
            cache[batch] = retained_inputs(store, batch)
        videos, comments, translations, _ = cache[batch]
        if row["video_id"] not in videos:
            continue
        cid = p.get("comment_id")
        kind = "comments" if cid else "videos"
        if len(examples[kind]) >= (6 if cid else 4):
            continue
        source_label = row["payload"]["label"]
        example = {
            "reviewer": p["reviewer"],
            "human_label": p["human_label"],
            "reference": source_label["content_reference"],
            "basis": p["basis"],
        }
        if not cid and not row["payload"].get("mnemonic_policy"):
            # Preserve the human record, but don't teach the former count rule.
            example["human_label"] = {k: v for k, v in p["human_label"].items()
                                      if k != "execution:mnemonic_devices"}
        if "viewpoints" in source_label:
            example.update(
                viewpoint_structure=source_label["viewpoint_structure"],
                viewpoints=[
                    {k: viewpoint[k] for k in [
                        "viewpoint_id", "speaker", "summary", "target", "speaker_sentiment"
                    ]}
                    for viewpoint in source_label["viewpoints"]
                ],
            )
        video_review = validated.get((row["id"], None))
        if video_review:
            human = video_review["human_label"]
            if "viewpoints" in human:
                example["viewpoint_structure"] = human["viewpoint_structure"]
                example["viewpoints"] = human["viewpoints"]
            else:
                example["reference"] = {
                    k: human["reference:" + k]
                    for k in ["speaker", "summary", "target", "speaker_sentiment"]
                }
        if cid:
            translated = translations.get(cid, {}).get("text_english")
            if not translated:
                continue
            example["text_english"] = translated[:2000]
        else:
            source, access = videos[row["video_id"]]
            example["title"] = source["title"]
            example["transcript_excerpt"] = " ".join(
                s["text"] for s in access["transcript_english"]
            )[:2400]
        examples[kind].append(example)
    return examples
