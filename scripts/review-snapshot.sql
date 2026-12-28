-- Replace __BATCH__ only with a validated YYYY-Www retained batch ID.
-- Private evidence: save the returned object locally, never print or publish it.
with retained as (
 select id from eiim.weekly_batches where id='__BATCH__' and created_at>=now()-interval '30 days'
), runs as (
 select r.* from eiim.pipeline_runs r join retained b on b.id=r.batch_id
 where r.purged_at is null
), selected_runs as (
 (select distinct on (video_id) * from runs
  where payload->>'policy_version'='english-access-1.0' and payload->>'eligible'='true'
    and coalesce(payload->>'transcript_language','en')='en'
    and payload->>'transcript_complete' is distinct from 'false'
    -- Match the Python full-audio gate for saved Whisper evidence.
    and (payload->>'caption_provider' is distinct from 'qwen3-asr' or (
      payload->>'transcription_model'='Qwen/Qwen3-ASR-0.6B'
      and nullif(payload->>'whisper_failure_record','') is not null
      and payload->>'whisper_detected_language'=payload->>'caption_source_language'
      and payload->>'caption_source_language' ~ '^[a-z]{2,3}$'
      and payload->>'caption_source_language'<>'und'
      and case when jsonb_typeof(payload->'transcription_language_probability')='number'
        then (payload->>'transcription_language_probability')::numeric between 0.6 and 1 else false end
      and payload->>'caption_translation'=case when payload->>'caption_source_language'='en' then 'none' else 'facebook/m2m100_418M' end
      and payload->>'transcript_complete'='true'
      and (payload#>>'{transcript_validation,alignment_model}'='Qwen/Qwen3-ForcedAligner-0.6B'
        or (payload#>>'{transcript_validation,alignment_model}'='Systran/faster-whisper-medium'
            and payload#>>'{transcript_validation,timing_witness}'='Systran/faster-whisper-medium'
            and jsonb_typeof(payload#>'{transcript_validation,timing_word_count}')='number'
            and payload#>>'{transcript_validation,timing_word_count}' ~ '^[1-9][0-9]*$'
            and payload#>'{transcript_validation,timing_word_count}'=payload#>'{transcript_validation,matched_timing_words}'))
      and payload#>>'{transcript_validation,qwen_validation}'='validated_local_english'
      and payload#>>'{transcript_validation,audio_complete}'='true'
      and payload#>>'{transcript_validation,speech_coverage,complete}'='true'
      and payload#>'{transcript_validation,speech_coverage,uncovered_seconds}'='0'::jsonb
    ))
    and (coalesce(payload->>'caption_provider','') not in ('faster-whisper','qwen3-asr')
      or case
        when jsonb_typeof(payload->'audio_duration_seconds')='number'
          and jsonb_typeof(payload#>'{transcript_validation,speech_coverage,speech_seconds}')='number'
        then (payload->>'audio_duration_seconds')::numeric>0 and (payload#>>'{transcript_validation,speech_coverage,speech_seconds}')::numeric>0 and (payload#>>'{transcript_validation,speech_coverage,speech_seconds}')::numeric<=(payload->>'audio_duration_seconds')::numeric
          and ((payload->>'audio_duration_seconds')::numeric<8 or (payload#>>'{transcript_validation,speech_coverage,speech_seconds}')::numeric>=greatest(0.5,(payload->>'audio_duration_seconds')::numeric*0.02))
        else false end)
    and payload_hash <> '7f4757c6b7c321d8773c2648205489d7a72abccb4500f7369a2f582fc0d84d65'
    and jsonb_array_length(coalesce(payload->'transcript_english','[]'::jsonb))>0
  order by video_id, payload->>'checked_at' desc, created_at desc, id desc)
 union
 (select distinct on (video_id) * from runs
  where payload->>'hybrid_version' in ('hybrid-framing-1.4','hybrid-framing-1.5','hybrid-framing-1.6','hybrid-framing-1.7','hybrid-framing-1.8') and payload ? 'label'
  order by video_id, payload->>'classified_at' desc, created_at desc, id desc)
 union
 (select distinct on (payload->>'comment_translation_id') * from runs
  where payload ? 'comment_translation_id'
  order by payload->>'comment_translation_id', payload->>'translated_at' desc, created_at desc, id desc)
 union
 (select distinct on (video_id) * from runs where payload ? 'engagement_video_id'
  order by video_id, payload->>'captured_at' desc, created_at desc, id desc)
)
select jsonb_build_object('as_of',now(),'tables',jsonb_build_object(
 'weekly_batches',coalesce((select jsonb_agg(to_jsonb(b)) from eiim.weekly_batches b join retained r on r.id=b.id),'[]'::jsonb),
 'sampled_videos',coalesce((select jsonb_agg(to_jsonb(s)) from eiim.sampled_videos s join retained r on r.id=s.batch_id where s.purged_at is null),'[]'::jsonb),
 'candidate_videos',coalesce((select jsonb_agg(to_jsonb(c)) from eiim.candidate_videos c join retained r on r.id=c.batch_id where c.purged_at is null and exists(select 1 from eiim.sampled_videos s where s.batch_id=c.batch_id and s.video_id=c.video_id and s.purged_at is null and s.payload->>'selected_for_sample'='true')),'[]'::jsonb),
 'pipeline_runs',coalesce((select jsonb_agg(to_jsonb(r)) from selected_runs r),'[]'::jsonb),
 'comments',coalesce((select jsonb_agg(to_jsonb(c)) from eiim.comments c join retained r on r.id=c.batch_id where c.purged_at is null),'[]'::jsonb),
 'human_validation',coalesce((select jsonb_agg(to_jsonb(h)) from eiim.human_validation h join retained r on r.id=h.batch_id where h.purged_at is null),'[]'::jsonb)
)) as snapshot;
