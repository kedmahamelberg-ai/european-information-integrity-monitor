"""Write immutable, verified Qwen envelopes for the existing saved-text handoff."""
import argparse
import datetime as dt
import json
import os
from pathlib import Path
import sys
import tempfile

from validation import compare


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--checkout', type=Path, required=True)
    parser.add_argument('--private', type=Path, required=True)
    parser.add_argument('--batch', required=True)
    args = parser.parse_args()
    sys.path[:0] = [str(args.checkout), str(args.checkout / 'src')]
    from scripts.local_recovery import retained
    from eiim.core import digest
    from eiim.language_access import classification_access, usable_english_transcript
    from eiim.storage import record

    batch, private = args.batch, args.private
    if not retained(batch, dt.datetime.now(dt.timezone.utc).date()):
        raise SystemExit('Retained batch required')
    prior = {}
    for line in (private / 'recovered-audio.jsonl').open():
        row = json.loads(line)['record']
        if row['batch_id'] == batch:
            prior[row['id']] = row
    entries = {}
    for line in (private / f'qwen-fallback-{batch}.jsonl').open():
        row = json.loads(line)
        if row.get('complete') is not True:
            continue
        vid = row['video_id']
        old = prior[row['whisper_record']]
        source = old['payload']
        candidate = row['candidate']
        language = candidate['source_language']
        duration = row['audio_duration']
        coverage = row['coverage']
        expected = row['expected_duration']
        if 'speech_regions' in row:
            from eiim.audio_transcripts import speech_coverage
            from timing import inspect
            words = candidate['words']
            reason, _, _ = inspect(words, row['speech_regions'], duration)
            independent = candidate.get('timing_corroboration', [])
            measured = speech_coverage(row['speech_regions'], words + independent)
            if reason not in {None, 'uncovered_detected_speech'} or measured != coverage or not measured['complete']:
                raise ValueError('Saved word intervals do not reproduce the coverage receipt')
        if (row['batch'] != batch or old['video_id'] != vid or not source.get('failure_reason')
                or abs(duration - expected) > max(.75, min(2, expected * .002))
                or compare(candidate, source, coverage, duration) != 'validated_local_english'):
            raise ValueError('Fallback evidence inconsistent')
        confidence = source.get('transcription_language_probability', source.get('audio_diagnostics', {}).get('language_probability'))
        declared = source.get('publisher_declared_language', source.get('original_language', 'und'))
        segments = [dict(text=part['english'], start=part['start'], duration=part['end']-part['start'])
                    for part in candidate['segments'] if part['source_text']]
        payload = dict(english_access_video_id=vid, policy_version='english-access-1.0', eligible=True,
                       status='english_audio_transcription', checked_at=row['checked_at'],
                       audio_attempted_at=row['checked_at'], audio_recovery_version='qwen-fallback-1.0',
                       caption_provider='qwen3-asr', caption_retrieval_mode='public_audio', caption_is_generated=True,
                       transcription_model=candidate['model'], caption_translation=candidate['translation_model'] or 'none',
                       publisher_declared_language=declared,
                       publisher_language_basis=source.get('publisher_language_basis', source.get('language_basis')),
                       original_language=language, caption_source_language=language,
                       language_basis='qwen_whisper_language_agreement', whisper_detected_language=language,
                       whisper_failure_record=old['id'], whisper_failure_reason=source['failure_reason'],
                       transcript_checked=True, transcript_complete=True, transcript_language='en',
                       transcript_english=segments, transcription_language_probability=confidence,
                       transcription_quality='automatic_unreviewed', audio_duration_seconds=duration,
                       transcript_validation=dict(qwen_validation='validated_local_english', audio_complete=True,
                             expected_duration=expected, speech_coverage=coverage,
                             alignment_model=candidate.get('alignment_model','Qwen/Qwen3-ForcedAligner-0.6B'), evidence_hash=digest(candidate)))
        if candidate.get('timing_witness'):
            payload['transcript_validation'].update(
                timing_witness=candidate['timing_witness'], matched_timing_words=candidate['matched_timing_words'],
                timing_word_count=candidate['timing_word_count'])
        if not usable_english_transcript(classification_access(batch, payload)):
            raise ValueError('Checkout does not accept this validated fallback')
        entries[vid] = record('pipeline_runs', batch, batch + ':hybrid-caption:' + digest([vid, payload]), payload, vid)
    target = private / f'qwen-handoff-{batch}.jsonl'
    with tempfile.NamedTemporaryFile(mode='w', dir=private, delete=False) as out:
        for entry in entries.values():
            out.write(json.dumps(entry) + '\n')
        out.flush()
        os.fsync(out.fileno())
    Path(out.name).replace(target)
    print('Validated for handoff:', len(entries))


if __name__ == '__main__':
    main()
