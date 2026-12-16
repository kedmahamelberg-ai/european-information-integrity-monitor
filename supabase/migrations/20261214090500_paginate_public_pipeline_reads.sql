-- Bound public-site pipeline reads to one retained batch and a 200-row keyset
-- page. The earlier whole-batch JSON aggregate timed out once W50 grew.
create or replace function public.eiim_read_pipeline_public_page(
  p_batch text, p_after text default '', p_limit integer default 200
)
returns jsonb
language plpgsql
stable
security definer
set search_path = ''
as $$
declare result jsonb;
begin
  if p_batch is null or p_batch = '' or p_after is null
      or p_limit is null or p_limit < 1 or p_limit > 200 then
    raise exception 'Invalid public pipeline page request';
  end if;
  select coalesce(jsonb_agg(jsonb_build_object(
    'id', r.id, 'batch_id', r.batch_id, 'video_id', r.video_id,
    'payload', r.payload, 'payload_hash', r.payload_hash,
    'purged_at', r.purged_at
  ) order by r.id collate "C"), '[]'::jsonb)
  into result
  from (
    select id, batch_id, video_id, payload, payload_hash, purged_at
    from eiim.pipeline_runs
    where batch_id = p_batch
      and id collate "C" > p_after collate "C"
      and purged_at is null
      and (
        payload ? 'hybrid_version'
        or payload ? 'english_access_video_id'
        or payload ? 'engagement_video_id'
        or payload ? 'comment_translation_id'
        or payload ? 'caption_recovery_report'
      )
    order by id collate "C"
    limit p_limit
  ) r;
  return result;
end;
$$;

revoke all on function public.eiim_read_pipeline_public_page(text,text,integer)
  from public, anon, authenticated;
grant execute on function public.eiim_read_pipeline_public_page(text,text,integer)
  to service_role;
