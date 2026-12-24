-- 1. Work/break overlap check: use a per-user advisory lock instead of locking
--    the profile row. Two simultaneous "start timer" requests deadlocked with the
--    row lock, because foreign keys already hold a share lock on that row.
create or replace function public.prevent_work_break_overlap() returns trigger
language plpgsql set search_path = '' as $$
declare
  clash boolean;
  new_range tstzrange := tstzrange(new.started_at, coalesce(new.ended_at, 'infinity'), '[)');
begin
  perform pg_advisory_xact_lock(7001, hashtext(new.user_id::text));
  if tg_table_name = 'task_sessions' then
    select exists (
      select 1 from public.break_sessions b
      where b.user_id = new.user_id
        and tstzrange(b.started_at, coalesce(b.ended_at, 'infinity'), '[)') && new_range
    ) into clash;
  else
    select exists (
      select 1 from public.task_sessions w
      where w.user_id = new.user_id
        and tstzrange(w.started_at, coalesce(w.ended_at, 'infinity'), '[)') && new_range
    ) into clash;
  end if;
  if clash then
    raise exception 'work time and break time cannot overlap' using errcode = '23P01';
  end if;
  return new;
end $$;

-- 2. Keep extensions out of the public schema (Supabase security advice).
--    Existing constraints keep working: they point at the operator classes directly.
create schema if not exists extensions;
alter extension btree_gist set schema extensions;
