-- Read the aggregate without registering or exposing a visitor session.
create or replace function public.monitor_visit_total()
returns bigint
language sql
stable
security invoker
set search_path = ''
as $$
  select visits from monitor_private.visit_counter where id = 1;
$$;
revoke all on function public.monitor_visit_total() from public, anon, authenticated;
grant execute on function public.monitor_visit_total() to service_role;
