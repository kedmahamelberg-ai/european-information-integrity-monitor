-- Only sampled public identifiers and acquisition status; no raw source text.
select jsonb_build_object(
  'as_of', now(),
  'inventory', coalesce(jsonb_agg(jsonb_build_object(
    'id', s.video_id,
    'batch', s.batch_id,
    'original_language', coalesce(c.payload->>'original_audio_language', 'und'),
    'transcript_policy', 'verified_english_speech_v1',
    'engagement', jsonb_build_object('duration', c.payload#>>'{raw_api_response,contentDetails,duration}'),
    'caption_state', case when exists (
      select 1 from eiim.pipeline_runs r
      where r.batch_id=s.batch_id and r.video_id=s.video_id and r.purged_at is null
        and r.payload->>'policy_version'='english-access-1.0'
        and r.payload->>'eligible'='true'
        and coalesce(r.payload->>'transcript_language','en')='en'
        and r.payload->>'transcript_complete' is distinct from 'false'
        -- New cohorts need measured Whisper speech, not a publisher language tag.
        and (s.batch_id < '2026-W52' or (
          r.payload->>'caption_provider' in ('faster-whisper','qwen3-asr')
          and r.payload->>'caption_source_language' ~ '^[a-z]{2,3}$'
          and r.payload->>'caption_source_language' <> 'und'
          and case when jsonb_typeof(r.payload->'transcription_language_probability')='number'
            then (r.payload->>'transcription_language_probability')::numeric between 0.6 and 1
            else false end
        ))
    -- Match the Python full-audio gate for saved Whisper evidence.
    and (r.payload->>'caption_provider' is distinct from 'qwen3-asr' or (
      r.payload->>'transcription_model'='Qwen/Qwen3-ASR-0.6B'
      and nullif(r.payload->>'whisper_failure_record','') is not null
      and r.payload->>'whisper_detected_language'=r.payload->>'caption_source_language'
      and r.payload->>'caption_source_language' ~ '^[a-z]{2,3}$'
      and r.payload->>'caption_source_language'<>'und'
      and case when jsonb_typeof(r.payload->'transcription_language_probability')='number'
        then (r.payload->>'transcription_language_probability')::numeric between 0.6 and 1 else false end
      and r.payload->>'caption_translation'=case when r.payload->>'caption_source_language'='en' then 'none' else 'facebook/m2m100_418M' end
      and r.payload->>'transcript_complete'='true'
      and (r.payload#>>'{transcript_validation,alignment_model}'='Qwen/Qwen3-ForcedAligner-0.6B'
        or (r.payload#>>'{transcript_validation,alignment_model}'='Systran/faster-whisper-medium'
            and r.payload#>>'{transcript_validation,timing_witness}'='Systran/faster-whisper-medium'
            and jsonb_typeof(r.payload#>'{transcript_validation,timing_word_count}')='number'
            and r.payload#>>'{transcript_validation,timing_word_count}' ~ '^[1-9][0-9]*$'
            and r.payload#>'{transcript_validation,timing_word_count}'=r.payload#>'{transcript_validation,matched_timing_words}'))
      and r.payload#>>'{transcript_validation,qwen_validation}'='validated_local_english'
      and r.payload#>>'{transcript_validation,audio_complete}'='true'
      and r.payload#>>'{transcript_validation,speech_coverage,complete}'='true'
      and r.payload#>'{transcript_validation,speech_coverage,uncovered_seconds}'='0'::jsonb
    ))
    and (coalesce(r.payload->>'caption_provider','') not in ('faster-whisper','qwen3-asr')
      or case
        when jsonb_typeof(r.payload->'audio_duration_seconds')='number'
          and jsonb_typeof(r.payload#>'{transcript_validation,speech_coverage,speech_seconds}')='number'
        then (r.payload->>'audio_duration_seconds')::numeric>0 and (r.payload#>>'{transcript_validation,speech_coverage,speech_seconds}')::numeric>0 and (r.payload#>>'{transcript_validation,speech_coverage,speech_seconds}')::numeric<=(r.payload->>'audio_duration_seconds')::numeric
          and ((r.payload->>'audio_duration_seconds')::numeric<8 or (r.payload#>>'{transcript_validation,speech_coverage,speech_seconds}')::numeric>=greatest(0.5,(r.payload->>'audio_duration_seconds')::numeric*0.02))
        else false end)
        and r.payload_hash <> '7f4757c6b7c321d8773c2648205489d7a72abccb4500f7369a2f582fc0d84d65'
        and jsonb_array_length(coalesce(r.payload->'transcript_english', '[]'::jsonb))>0
    ) then 'saved' else 'unverified' end
  ) order by s.batch_id desc, s.video_id), '[]'::jsonb)
) as inventory
from eiim.sampled_videos s
join eiim.weekly_batches b on b.id=s.batch_id
join eiim.candidate_videos c on c.batch_id=s.batch_id and c.video_id=s.video_id and c.purged_at is null
where s.purged_at is null and s.payload->>'selected_for_sample'='true'
  and b.created_at >= now()-interval '30 days'
  and 'sampling_complete'=any(b.completed_stages);
