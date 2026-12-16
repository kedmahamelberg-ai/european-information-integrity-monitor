-- The weekly country check needs only search terms, not multi-MB API responses.
-- Keep raw YouTube observations private and avoid aggregating their full payloads.
create or replace function public.eiim_recorded_youtube_queries(p_batch text)
returns jsonb language sql stable security definer set search_path = '' as $$
  select coalesce(jsonb_agg(q.query order by q.query), '[]'::jsonb)
  from (
    select distinct r.payload #>> '{parameters,q}' as query
    from eiim.search_requests r
    where r.batch_id = p_batch
      and r.purged_at is null
      and r.payload->>'resource' = 'search'
      and jsonb_typeof(r.payload #> '{parameters,q}') = 'string'
  ) q;
$$;
revoke all on function public.eiim_recorded_youtube_queries(text)
  from public, anon, authenticated;
grant execute on function public.eiim_recorded_youtube_queries(text)
  to service_role;
notify pgrst, 'reload schema';
