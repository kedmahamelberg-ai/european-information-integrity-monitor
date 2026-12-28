"""Reconcile measured source-word intervals from two independent recognizers."""
from difflib import SequenceMatcher
from math import isfinite
import unicodedata

QWEN = 'Qwen/Qwen3-ForcedAligner-0.6B'
WHISPER = 'Systran/faster-whisper-medium'
VERSION = 'source-word-timing-3'


def needs_timing_retry(attempt):
    if attempt.get('timing_version') == VERSION:
        return False
    if attempt['status'] in {'speech_coverage_incomplete','alignment_unavailable'}:
        return True
    return (attempt.get('timing_version') == 'source-word-timing-2' and attempt.get('native_invalid_words',0)>0
            and attempt['status'] in {'invalid_word_timestamps','uncovered_detected_speech'})


def token(text):
    return ''.join(c for c in unicodedata.normalize('NFKC', text).casefold() if c.isalnum())


def valid_word(word, duration):
    start, end = word['start'], word['end']
    return isfinite(start) and isfinite(end) and 0 <= start < end <= duration + .25


def inspect(words, regions, duration):
    from eiim.audio_transcripts import speech_coverage
    usable = [w for w in words if valid_word(w, duration)]
    coverage = speech_coverage(regions, usable)
    invalid = len(words) - len(usable)
    unordered = any(b['start'] < a['start'] for a, b in zip(words, words[1:]))
    if not regions:
        reason = 'no_detected_speech'
    elif not words:
        reason = 'word_timing_unavailable'
    elif invalid or unordered:
        reason = 'invalid_word_timestamps'
    elif not coverage['complete']:
        reason = 'uncovered_detected_speech'
    else:
        reason = None
    return reason, coverage, invalid


def reconcile(candidate, measured, regions, duration):
    """Use only actually observed times for exact lexical matches in sequence."""
    original = candidate['words']
    parts = [p for p in candidate['segments'] if p['source_text']]
    if original:
        wanted = [token(w['text']) for w in original]
    else:
        wanted = [token(w) for p in parts for w in p['source_text'].split() if token(w)]
    indices = [i for i,w in enumerate(measured) if token(w['text'])]
    observed = [token(measured[i]['text']) for i in indices]
    if not original and (not wanted or wanted != observed):
        return None
    blocks = SequenceMatcher(None, wanted, observed, autojunk=False).get_matching_blocks()
    replacements = {}
    for block in blocks:
        if block.size < 2:
            continue
        for offset in range(block.size):
            i, j = block.a + offset, indices[block.b + offset]
            w = measured[j]
            if not valid_word(w, duration) or w['probability'] < .70 or w['end']-w['start'] > 2:
                continue
            if original and max(abs(w[k]-original[i][k]) for k in ('start','end')) > .40:
                continue
            replacements[i] = dict(text=original[i]['text'] if original else w['text'],
                                   start=w['start'], end=w['end'])
    candidate['witness_matched_words'] = len(replacements)
    if not replacements or (not original and len(replacements) != len(wanted)):
        return None
    if original:
        # Keep credible native times where possible. Try the second recognizer's
        # corroborated intervals if the repaired native pass still misses speech.
        options = [[replacements.get(i,w) if not valid_word(w,duration) else w
                    for i,w in enumerate(original)],
                   [replacements.get(i,w) for i,w in enumerate(original)]]
    else:
        options = [[replacements[i] for i in range(len(wanted))]]
    best = None
    for words in options:
        reason, coverage, invalid = inspect(words, regions, duration)
        if reason not in {None, 'uncovered_detected_speech'}:
            continue
        # Both intervals were observed on this audio for the same word. Count
        # their actual union, never the gap between two disjoint observations.
        corroboration = []
        if original:
            for i, second in replacements.items():
                first = original[i]
                if (valid_word(first, duration) and min(first['end'], second['end']) >
                        max(first['start'], second['start'])):
                    corroboration.extend((first, second))
        from eiim.audio_transcripts import speech_coverage
        coverage = speech_coverage(regions, words + corroboration)
        if best is None or coverage['uncovered_seconds'] < best[0]['uncovered_seconds']:
            best = (coverage, words, corroboration)
        if coverage['complete']:
            break
    if best is not None:
        coverage, words, corroboration = best
        sizes = []
        if original:
            # Infer.py records the aligner's actual per-part token count.
            sizes = [p['word_count'] for p in parts]
        else:
            sizes = [sum(bool(token(w)) for w in p['source_text'].split()) for p in parts]
        if sum(sizes) != len(words) or min(sizes) < 1:
            return None
        index = 0
        for p, n in zip(parts, sizes):
            p.update(start=words[index]['start'], end=words[index+n-1]['end'])
            index += n
        candidate.update(words=words, status='aligned', alignment_model=QWEN if original else WHISPER,
                         timing_witness=WHISPER, timing_corroboration=corroboration, matched_timing_words=len(replacements),
                         timing_word_count=len(words))
        return coverage
    return None


def speech_clips(regions, duration):
    """Reuse the parent's VAD measurements in original recording time."""
    clips = []
    for r in regions:
        start, end = max(0, r['start']-.4), min(duration, r['end']+.4)
        if clips and start <= clips[-1][1]:
            clips[-1][1] = max(clips[-1][1], end)
        else:
            clips.append([start, end])
    return [t for pair in clips for t in pair]


def measure(wave, model_path, regions):
    from faster_whisper import WhisperModel
    model = WhisperModel(str(model_path), device='cpu', compute_type='int8',
                         cpu_threads=2, num_workers=1, local_files_only=True)
    segments, info = model.transcribe(wave, task='transcribe', word_timestamps=True,
                                     vad_filter=False, clip_timestamps=speech_clips(regions,len(wave)/16000),
                                     condition_on_previous_text=False, beam_size=5)
    words = [dict(text=w.word, start=w.start, end=w.end, probability=w.probability)
             for s in segments for w in s.words or []]
    return dict(words=words, language=info.language, confidence=info.language_probability)


if __name__ == '__main__':
    import json
    from pathlib import Path
    import sys
    import numpy as np
    folder, model_dir = map(Path, sys.argv[1:])
    result = measure(np.load(folder/'wave.npy', allow_pickle=False), model_dir,
                     json.loads((folder/'regions.json').read_text()))
    (folder/'witness.json').write_text(json.dumps(result))
