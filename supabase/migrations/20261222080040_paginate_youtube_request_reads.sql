-- Preserve the private eiim_read envelope without aggregating a batch at once.
create function public.eiim_read_search_page(
  p_batch text, p_after text default '', p_limit integer default 25
) returns jsonb language plpgsql stable security invoker
set search_path = ''
as $$
begin
  if p_batch is null or p_batch = '' or p_after is null
     or p_limit is null or p_limit not between 1 and 25 then
    raise exception 'Invalid search request page';
  end if;
  return (
    select coalesce(jsonb_agg(to_jsonb(r) order by r.id collate "C"), '[]'::jsonb)
    from (
      select id, batch_id, video_id, payload, payload_hash, purged_at
      from eiim.search_requests
      where batch_id = p_batch and id collate "C" > p_after collate "C"
      order by id collate "C" limit p_limit
    ) r
  );
end;
$$;
revoke all on function public.eiim_read_search_page(text,text,integer)
  from public, anon, authenticated;
grant execute on function public.eiim_read_search_page(text,text,integer) to service_role;
