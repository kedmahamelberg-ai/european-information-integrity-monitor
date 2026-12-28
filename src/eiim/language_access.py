"""Versioned English review eligibility; source language is never overwritten."""

import math
import re
from collections import Counter

from .core import now

POLICY_VERSION = "english-access-1.0"

# Audited source/label records whose English evidence cannot support a label.
# Hashes identify immutable records, so a later corrected transcript or label
# can become eligible without suppressing the video permanently.
QUARANTINED_TRANSCRIPT_HASHES = frozenset({
    "7f4757c6b7c321d8773c2648205489d7a72abccb4500f7369a2f582fc0d84d65",
})
QUARANTINED_LABEL_IDS = frozenset({
    "2026-W40:hybrid:hybrid-framing-1.4:-vCnvdiXv2s:388d431769301e06d69e",
})


def lexical_transcript(segments):
    """Humming and non-speech captions cannot support a content label."""
    text = " ".join(s.get("text", "") for s in segments)
    text = re.sub(r"\[(?:music|humming|laughter|applause|silence|inaudible)\]|\((?:music|humming|laughter|applause|silence|inaudible)\)", " ", text, flags=re.I)
    words = re.findall(r"[a-z]+", text.casefold())
    return any(not re.fullmatch(r"h+m+|m+|u+h+|u+m+|a+h+|o+h+", word)
               for word in words)


def apparent_caption_language_mismatch(segments):
    """Withhold a track marked English when its words are clearly not English.

    This deliberately requires long, strong evidence. Short captions and a few
    quoted foreign words remain eligible for ordinary source review.
    """
    words = Counter(re.findall(
        r"[a-z]+", " ".join(s.get("text", "") for s in segments).casefold()
    ))
    if sum(words.values()) < 80:
        return False
    english = sum(words[w] for w in (
        "the", "and", "to", "of", "in", "is", "it", "for", "with", "that",
        "this", "you", "we", "they", "was", "are", "on", "as", "from",
    ))
    foreign_markers = (
        ("de", "het", "een", "en", "van", "dat", "niet", "ik", "wij",
         "voor", "zijn", "maar", "ook", "op", "met", "die", "dit", "aan", "als"),
        ("le", "la", "les", "des", "que", "qui", "pas", "avec", "pour",
         "dans", "est", "une", "aux", "nous", "vous", "ils", "elles"),
        ("el", "la", "los", "las", "que", "por", "para", "con", "del",
         "una", "es", "son", "pero", "estamos", "nosotros", "ellos"),
        ("und", "der", "die", "das", "nicht", "ich", "wir", "mit", "auf",
         "zu", "den", "von", "ein", "eine", "ist", "sich", "sie"),
    )
    return any(
        (score := sum(words[w] for w in markers)) >= 20
        and score >= 2 * max(english, 1)
        for markers in foreign_markers
    )


def video_duration_seconds(video):
    raw = (video.get("raw_api_response", {}).get("contentDetails", {}).get("duration")
           or video.get("engagement", {}).get("duration"))
    match = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+(?:\.\d+)?)S)?", raw or "")
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    duration = 3600 * int(hours or 0) + 60 * int(minutes or 0) + float(seconds or 0)
    return duration if duration > 0 else None


def caption_span_matches_video(segments, duration):
    """Reject a visibly clipped or mismatched public caption track."""
    if not segments or duration is None:
        return False
    try:
        spans = [(float(s["start"]), float(s["start"]) + float(s["duration"]))
                 for s in segments]
    except (KeyError, TypeError, ValueError):
        return False
    if any(not (math.isfinite(start) and math.isfinite(end))
           or start < 0 or end < start for start, end in spans):
        return False
    tolerance = max(3.0, duration * 0.03)
    return (
        min(start for start, _ in spans) <= tolerance
        and max(end for _, end in spans) >= duration - tolerance
        and max(end for _, end in spans) <= duration + max(3.0, duration * 0.05)
    )


def credible_whisper_speech(access):
    """Reject tiny speech detections standing in for an entire audio download."""
    if access.get("caption_provider") not in {"faster-whisper", "qwen3-asr"}:
        return True
    duration = access.get("audio_duration_seconds")
    coverage = access.get("transcript_validation", {}).get("speech_coverage", {})
    speech_seconds = coverage.get("speech_seconds")
    if (type(duration) not in (int, float) or not math.isfinite(duration)
            or duration <= 0 or type(speech_seconds) not in (int, float)
            or not math.isfinite(speech_seconds)
            or not 0 < speech_seconds <= duration):
        return False
    return duration < 8 or speech_seconds >= max(0.5, duration * 0.02)


def validated_qwen_fallback(access):
    """Only the verified local handoff can supply Qwen classification evidence."""
    v = access.get("transcript_validation") or {}
    coverage = v.get("speech_coverage") or {}
    source = access.get("caption_source_language")
    aligner = v.get("alignment_model")
    alternate = (aligner == "Systran/faster-whisper-medium" and v.get("timing_witness") == aligner
                 and type(v.get("timing_word_count")) is int and v["timing_word_count"] > 0
                 and type(v.get("matched_timing_words")) is int
                 and v["timing_word_count"] == v["matched_timing_words"])
    return bool(
        access.get("transcript_complete") is True
        and access.get("transcription_model") == "Qwen/Qwen3-ASR-0.6B"
        and access.get("whisper_failure_record")
        and access.get("whisper_detected_language") == source
        and access.get("caption_translation") == ("none" if source == "en" else "facebook/m2m100_418M")
        and v.get("qwen_validation") == "validated_local_english"
        and (aligner == "Qwen/Qwen3-ForcedAligner-0.6B" or alternate)
        and v.get("audio_complete") is True and coverage.get("complete") is True
        and coverage.get("uncovered_seconds") == 0
    )


def usable_english_transcript(access):
    """A saved fragment or a flagged partial transcript is not full evidence."""
    return bool(
        access.get("eligible")
        and primary_language(access.get("transcript_language") or "en") == "en"
        and access.get("transcript_complete") is not False
        and access.get("_payload_hash") not in QUARANTINED_TRANSCRIPT_HASHES
        and (access.get("caption_provider") != "qwen3-asr" or validated_qwen_fallback(access))
        and credible_whisper_speech(access)
        and lexical_transcript(access.get("transcript_english", []))
        and not apparent_caption_language_mismatch(access.get("transcript_english", []))
    )


def publishable_label(row):
    """A label made from truncated or quarantined evidence stays private."""
    return (
        row["id"] not in QUARANTINED_LABEL_IDS
        and row["payload"].get("transcript_truncated") is not True
    )


def primary_language(code):
    return (code or "und").lower().replace("_", "-").split("-")[0]


def confident_whisper_language(access):
    """Return a measured source language only for complete accepted speech."""
    language = access.get("caption_source_language")
    confidence = access.get("transcription_language_probability")
    if (access.get("caption_provider") not in {"faster-whisper", "qwen3-asr"}
            or not usable_english_transcript(access)
            or not isinstance(language, str)
            or not re.fullmatch(r"[a-z]{2,3}", language) or language == "und"
            or type(confidence) not in (int, float)
            or not math.isfinite(confidence) or not .6 <= confidence <= 1):
        return None
    return language


def whisper_detected_access(access):
    """Use measured speech language without mutating retained source evidence."""
    language = confident_whisper_language(access)
    if language is None:
        return access
    declared = access.get("publisher_declared_language", access.get("original_language", "und"))
    return dict(access, original_language=language,
                publisher_declared_language=declared,
                publisher_language_basis=access.get("publisher_language_basis", access.get("language_basis")),
                language_basis=("qwen_whisper_language_agreement" if access.get("caption_provider") == "qwen3-asr"
                                else "whisper_language_detection"),
                source_language_disagreement=primary_language(declared) not in {"und", language})


def classification_access(batch, access):
    """New cohorts require Whisper; preserve the immutable retained envelope."""
    from .speech_policy import whisper_required
    if not whisper_required(batch):
        return access
    if confident_whisper_language(access) is None:
        return dict(access, eligible=False, status="awaiting_verified_whisper",
                    whisper_verification_required=True)
    return dict(whisper_detected_access(access), whisper_verification_required=False)


def audio_language(video):
    return (
        video.get("original_audio_language")
        or video.get("raw_api_response", {})
        .get("snippet", {})
        .get("defaultAudioLanguage")
        or "und"
    )


def declared_access(video):
    language = audio_language(video)
    return {
        "english_access_video_id": video["video_id"],
        "policy_version": POLICY_VERSION,
        "original_language": language,
        "language_basis": (
            "publisher_audio_metadata" if language != "und" else "unknown"
        ),
        "eligible": primary_language(language) == "en",
        "status": (
            "english_audio"
            if primary_language(language) == "en"
            else "english_access_unverified"
        ),
        "checked_at": now(),
        "transcript_english": [],
    }


def access_records(rows):
    records = {}
    for r in sorted(rows, key=lambda r: r["payload"].get("checked_at", "")):
        p = r["payload"]
        if (
            not r.get("purged_at")
            and p.get("policy_version") == POLICY_VERSION
            and p.get("english_access_video_id")
        ):
            key = (r["batch_id"], p["english_access_video_id"])
            current = dict(p, _payload_hash=r.get("payload_hash"))
            previous = records.get(key, {})
            # A later failed lookup must not erase already saved source evidence.
            if usable_english_transcript(previous) and not usable_english_transcript(current):
                continue
            records[key] = current
    return records


def video_access(video, batch, records):
    return records.get((batch, video.get("video_id")), declared_access(video))


def caption_state(access):
    if usable_english_transcript(access):
        return "saved"
    if access.get("transcript_english") and (
        access.get("transcript_complete") is False
        or access.get("_payload_hash") in QUARANTINED_TRANSCRIPT_HASHES
    ):
        return "incomplete"
    if access.get("failure_reason") in {"IpBlocked", "RequestBlocked", "AudioAccessBlocked"} or access.get("direct_failure_reason") in {"IpBlocked", "RequestBlocked"}:
        return "blocked"
    if access.get("status") == "no_english_captions" or access.get("failure_reason") == "TranscriptsDisabled":
        return "unavailable"
    return "unverified"


class EnglishCaptionAccess:
    """Public tracks only. No cookies, proxy bypass, or invented availability."""

    def __init__(self, api=None):
        self.api = api
        self.blocked = None

    def check(self, video, retrieve_english_audio=False):
        result = declared_access(video)
        if result["eligible"] and not retrieve_english_audio:
            return result
        result["transcript_checked"] = True
        if self.blocked:
            return dict(result, failure_reason=self.blocked)
        if self.api is None:
            from requests import Session
            from youtube_transcript_api import YouTubeTranscriptApi

            class BoundedSession(Session):
                def request(self, *args, **kwargs):
                    kwargs.setdefault("timeout", 15)
                    return super().request(*args, **kwargs)

            self.api = YouTubeTranscriptApi(http_client=BoundedSession())
        try:
            tracks = list(self.api.list(video["video_id"]))
            generated = [t for t in tracks if t.is_generated]
            if result["original_language"] == "und" and len(generated) == 1:
                result.update(
                    original_language=generated[0].language_code,
                    language_basis="automatic_caption_source_language",
                )
            english = sorted(
                [t for t in tracks if primary_language(t.language_code) == "en"],
                key=lambda t: t.is_generated,
            )
            choices = [(t, False) for t in english]
            # User explicitly accepts successful YouTube English auto-translation.
            for t in tracks:
                if (
                    primary_language(t.language_code) != "en"
                    and t.is_translatable
                    and any(
                        (
                            x.get("language_code")
                            if isinstance(x, dict)
                            else x.language_code
                        )
                        == "en"
                        for x in t.translation_languages
                    )
                ):
                    choices.append((t, True))
            failures = []
            for original, auto_translated in choices:
                try:
                    translated = original.translate("en") if auto_translated else original
                    fetched = translated.fetch()
                except Exception as error:
                    reason = type(error).__name__
                    if reason in {"RequestBlocked", "IpBlocked"}:
                        self.blocked = reason
                        return dict(result, failure_reason=reason)
                    failures.append(reason)
                    continue
                segments = fetched.to_raw_data()
                if not segments or not any(s.get("text", "").strip() for s in segments):
                    continue
                if apparent_caption_language_mismatch(segments):
                    failures.append("CaptionLanguageMismatch")
                    continue
                duration = video_duration_seconds(video)
                if duration is not None and not caption_span_matches_video(segments, duration):
                    failures.append("CaptionSpanIncomplete")
                    continue
                return dict(
                    result,
                    eligible=True,
                    status=(
                        "english_auto_translated_captions"
                        if auto_translated
                        else "english_caption_track"
                    ),
                    caption_source_language=original.language_code,
                    caption_is_generated=original.is_generated,
                    caption_translation=(
                        "youtube_auto_translation" if auto_translated else "none"
                    ),
                    transcript_language="en",
                    transcript_english=segments,
                )
            if failures:
                return dict(result, failure_reason=failures[-1])
            return dict(
                result,
                status="english_audio" if result["eligible"] else "no_english_captions",
            )
        except Exception as error:
            reason = type(error).__name__
            if reason in {
                "RequestBlocked",
                "IpBlocked",
            }:
                self.blocked = reason
            return dict(result, failure_reason=reason)


TRANSLATION_VERSION = "english-comment-1.1"


def translated_comment(comment, classifier):
    """Keep the original text/language and provide separate English labeling text."""
    original = comment["text_original"]
    language = comment.get("original_language", comment.get("language", "und"))
    # Emoji and punctuation can carry sentiment, but have no words to translate.
    # Preserve them exactly without asking the model to invent English text.
    if original.strip() and not any(char.isalnum() for char in original):
        return {
            "comment_translation_id": comment["comment_id"],
            "original_language": language,
            "translation_detected_language": "und",
            "text_english": original,
            "translation_version": TRANSLATION_VERSION,
            "translation_status": "nonlexical_preserved",
            "translation_model": "deterministic_nonlexical",
            "translated_at": now(),
            "label_language": "en",
        }
    result = classifier.translate(original)
    return {
        "comment_translation_id": comment["comment_id"],
        "original_language": language,
        "translation_detected_language": result["parsed"]["source_language"],
        "text_english": result["parsed"]["text_english"],
        "translation_version": TRANSLATION_VERSION,
        "translation_status": (
            "original_english_verified"
            if primary_language(result["parsed"]["source_language"]) == "en"
            else "machine_translated"
        ),
        "translation_model": result["model_version"],
        "translated_at": result["classification_timestamp"],
        "label_language": "en",
    }
