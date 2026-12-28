"""Verbal retrieval cues. Never infer audiovisual absence from a transcript."""
import hashlib
import json
import re
from functools import lru_cache

from .core import ROOT

POLICY = "retrieval-cue-v1"
CATEGORY = "mnemonic_devices"
NEGATIVE = "not_observed_in_transcript"
UNKNOWN = "not_observable"
NO_CUE = "No distinctive verbal recall cue identified in the retained text. Sound and imagery were not assessed."
LIMIT = "Evidence is incomplete or ambiguous. No conclusion about the full video."
REASONS = {
    "callback": "The closing refusal echoes the opening strip of land that always said no, linking Portugal’s independence to a repeated answer.",
    "nine": "The opening pairs nine reasons with nine years, using the same number to link the list to Finland’s ranking.",
    "neglect": "Three parallel clauses reinforce an accusation that the threat to Albanian territory was ignored.",
    "wish": "A recurring wish introduces a sequence of rhyming images of peace.",
    "reversal": "The reversed clauses make the speaker’s claim about the relation between wealth and poverty easy to reconstruct.",
    "monaco": "The compact opening claim returns as the conclusion, pairing non-annexation with an explanation.",
    "finality": "The repeated closing formula frames the speaker’s claim about Kosovo as settled.",
    "signoff": "The closing formula links this example to the next instalment about Dutch life.",
    "motto": "The quiz uses the national motto as a clue to recall the country.",
    "unknown_history": "The recurring refrain ties distinct accounts of wartime suffering to a shared claim of public ignorance.",
    "drive": "The three-beat refrain links the Malinois to its defining drive.",
    "idiom": "The lesson rehearses a proverb and explicitly pairs it with its meaning.",
    "oxi": "The opening refusal returns in the closing reference to the Greek commemoration.",
    "series": "The recurring question frames the series as a second-person life story in a new country.",
    "protest": "The paired contrasts compress the demonstrators’ claim about unequal burdens into a banner slogan.",
    "salute": "The closing national salute signals Ukrainian solidarity.",
    "nations": "The parallel closing acclamations link the two countries to a shared political appeal.",
    "priority": "The three-part ranking puts Italy in every position to reinforce national priority.",
    "punchline": "The recurring punchline recalls the fictional rule for claiming countries by name.",
}


def words(text):
    return re.findall(r"\w+", text.casefold())


def supported(entry):
    """Validate the structure and grounding of an association, not its effect."""
    parts = [s.strip() for s in entry["rationale"].split("|")]
    if len(parts) != 4:
        return False
    kind, cue, target, link = parts
    if kind.lower() not in {"slogan", "catchphrase", "refrain", "wordplay", "memory aid"}:
        return False
    if (not words(cue) or not words(target) or len(words(link)) < 5
            or cue not in entry["evidence"]["quote"]
            or not entry["evidence"]["source_id"].startswith("transcript")
            or re.search(r"\[(?:music|applause|cheering)\]", cue, re.I)):
        return False
    # A country or institution repeated as a subject is not a rhetorical hook.
    tokens = words(cue)
    if tokens == words(target) or (len(tokens) > 1 and len(set(tokens)) < 2):
        return False
    if len(tokens) > 1 and any(tokens == tokens[:i] * (len(tokens) // i)
                               for i in range(1, len(tokens) // 2 + 1)):
        return False
    if len(tokens) == 1 and not re.search(
            r"\b(motto|slogan|chant|one word|acronym)\b", entry["evidence"]["quote"], re.I):
        return False
    if re.search(r"\b(?:mentions?|mentioned|occurrences?|appears?|occurs?|times|"
                 r"repeated name|name repetition|name is repeated|background music)\b", link, re.I):
        return False
    return bool(re.search(r"\b(?:associat|link|connect|recall|remind|evok|reinforc|"
                          r"encapsulat|summaris|summariz|signal|symboli|anchor|distill|"
                          r"identif|compress|tie|frame|represent|convey|capture)\w*", link, re.I))


def guard(entry, document):
    """Withhold ungrounded positives locally without a model retry."""
    if entry["category"] != CATEGORY:
        return
    if entry["status"] == "present" and supported(entry):
        return
    if entry["status"] == UNKNOWN:
        return
    limited = document.get("transcript_truncated") or not any(
        s["id"].startswith("transcript") and s["text"].strip()
        for s in document.get("sections", []))
    if entry["status"] == "present":
        # Repetition alone is insufficient. A malformed cue is inconclusive.
        limited = limited or not re.search(
            r"\b(repeat\w*|mention\w*|times|occurs?|recurs?|background music)\b",
            entry["rationale"], re.I)
    entry.update(status=UNKNOWN if limited else NEGATIVE,
                 evidence={"quote": "", "source_id": ""},
                 rationale=LIMIT if limited else NO_CUE)


@lru_cache(maxsize=1)
def rulings():
    return json.loads((ROOT / "config/mnemonic-review-v1.json").read_text())


def fingerprint(row, entry):
    p = row["payload"]
    fields = [row["batch_id"], row["video_id"], p.get("classified_at"),
              entry["status"], entry["rationale"], entry["evidence"]["source_id"],
              entry["evidence"]["quote"]]
    return hashlib.sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def project(row, transcripts):
    """Apply a pinned reading to an immutable model record; retain the review hash."""
    p = row["payload"]
    if p.get("mnemonic_policy") or p.get("human_validated"):
        return row
    label = p["label"]
    entry = next((e for e in label.get("execution", []) if e["category"] == CATEGORY), None)
    if not entry or not p.get("classified_at"):
        return row
    ruling = rulings().get(fingerprint(row, entry))
    if not ruling:
        return row
    result = dict(entry, status=NEGATIVE, rationale=NO_CUE, evidence={"quote": "", "source_id": ""})
    if ruling == "limited":
        result.update(status=UNKNOWN, rationale=LIMIT)
    elif ruling != "text":
        reason, start, end, checksum = ruling
        segments = transcripts().get((row["batch_id"], row["video_id"]), {}).get("transcript_english", [])
        text = " ".join(s["text"] for s in segments)
        quote = text[start:end]
        if not quote or hashlib.sha256(quote.encode()).hexdigest() != checksum:
            result.update(status=UNKNOWN, rationale=LIMIT)
        else:
            result.update(status="present", rationale=REASONS[reason],
                          evidence={"source_id": "transcript", "quote": quote})
    updated = dict(label, execution=[result if e is entry else e for e in label["execution"]])
    return dict(row, payload=dict(p, label=updated, mnemonic_policy=POLICY))
