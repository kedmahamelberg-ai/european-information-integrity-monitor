"""Validate fallback evidence against the recording and independent language evidence."""
import math
from difflib import SequenceMatcher
import re


def compare(candidate, prior, coverage, duration):
    from eiim.language_access import apparent_caption_language_mismatch, lexical_transcript
    if candidate['status'] != 'aligned':
        return candidate['status']
    if not coverage.get('complete'):
        return 'speech_coverage_incomplete'
    speech = coverage['speech_seconds']
    if not 0 < speech <= duration or (duration >= 8 and speech < max(0.5, duration * 0.02)):
        return 'insufficient_speech'
    parts = [p for p in candidate['segments'] if p['source_text']]
    if not parts or any(not p['english'].strip() for p in parts):
        return 'missing_english_segment'
    segments = [{'text': p['english']} for p in parts]
    words = re.findall(r"\w+", candidate['english'].casefold())
    if (not lexical_transcript(segments) or apparent_caption_language_mismatch(segments)
            or len(words) < speech / 3 or (len(words) >= 20 and len(set(words)) < 10)):
        return 'english_text_requires_review'
    return independent_reference_hold(candidate, prior) or 'validated_local_english'


def independent_reference_hold(candidate, prior):
    """Word timing cannot change the detected language or agreement between the two texts."""
    language = candidate['source_language']
    previous = prior.get('audio_diagnostics', {})
    confidence = prior.get('transcription_language_probability', previous.get('language_probability'))
    detected = prior.get('caption_source_language', previous.get('language'))
    if (language == 'und' or language != detected or type(confidence) not in (int, float)
            or not math.isfinite(confidence) or not 0.6 <= confidence <= 1):
        return 'source_language_requires_review'
    # Existing incomplete Whisper output supplies an independent translation check.
    # A missing or divergent reference leaves the candidate available for audio review.
    reference = ' '.join(s['text'] for s in prior.get('transcript_english', []))
    ref_words = re.findall(r"\w+", reference.casefold())
    words = re.findall(r"\w+", candidate['english'].casefold())
    if not ref_words or not words:
        return 'requires_audio_review'
    matches = sum(m.size for m in SequenceMatcher(None, ref_words, words, autojunk=False).get_matching_blocks())
    if matches < 0.75 * len(ref_words) or matches < 0.60 * len(words):
        return 'requires_audio_review'
    return None
