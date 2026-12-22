-- MyProductivity initial schema (step 3)
-- Conventions: uuid primary keys, text + CHECK instead of enums, every user
-- table has user_id, composite foreign keys (id, user_id) so a row can never
-- point at another user's row, history tables use ON DELETE RESTRICT.

create extension if not exists btree_gist;

-- ---------------------------------------------------------------------------
-- helpers
-- ---------------------------------------------------------------------------
create or replace function public.set_updated_at() returns trigger
language plpgsql set search_path = '' as $$
begin
  new.updated_at = now();
  return new;
end $$;

-- ---------------------------------------------------------------------------
-- profiles and preferences
-- ---------------------------------------------------------------------------
create table profiles (
  id           uuid primary key references auth.users (id) on delete cascade,
  display_name text,
  created_at   timestamptz not null default now()
);

create table user_preferences (
  user_id                    uuid primary key references profiles (id) on delete cascade,
  timezone                   text not null default 'Europe/Amsterdam',
  week_starts_on             smallint not null default 1 check (week_starts_on in (0, 1)),
  end_of_day_time            time not null default '22:00',
  daily_work_goal_minutes    integer not null default 360 check (daily_work_goal_minutes > 0),
  theme                      text not null default 'light' check (theme in ('light', 'dark')),
  score_weights              jsonb not null default '{"task_completion":30,"time_utilisation":20,"planned_vs_actual":20,"habit_completion":15,"goal_progress":15}',
  notification_settings      jsonb not null default '{}',
  updated_at                 timestamptz not null default now()
);
create trigger trg_user_preferences_updated before update on user_preferences
  for each row execute function set_updated_at();

-- ---------------------------------------------------------------------------
-- categories, recurrence, tasks
-- ---------------------------------------------------------------------------
create table categories (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references profiles (id) on delete cascade,
  name        text not null check (length(trim(name)) > 0),
  color       text not null default '#2F5BFF',
  icon        text,
  archived_at timestamptz,
  created_at  timestamptz not null default now(),
  unique (id, user_id)
);
create unique index categories_user_name_key on categories (user_id, lower(name));

create table recurrence_rules (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references profiles (id) on delete cascade,
  freq        text not null check (freq in ('daily', 'weekly', 'monthly')),
  every_n     integer not null default 1 check (every_n > 0),
  weekdays    smallint[],            -- 1 = Monday ... 7 = Sunday, for weekly rules
  until_date  date,
  created_at  timestamptz not null default now(),
  unique (id, user_id)
);

create table tasks (
  id                 uuid primary key default gen_random_uuid(),
  user_id            uuid not null references profiles (id) on delete cascade,
  category_id        uuid not null,
  title              text not null check (length(trim(title)) > 0),
  notes              text,
  priority           text not null default 'medium' check (priority in ('low', 'medium', 'high')),
  status             text not null default 'todo' check (status in ('todo', 'in_progress', 'completed', 'cancelled')),
  estimate_minutes   integer check (estimate_minutes is null or estimate_minutes > 0),
  due_date           date,
  completed_at       timestamptz,
  deleted_at         timestamptz,   -- soft delete
  recurrence_rule_id uuid,
  occurrence_date    date,          -- set on rows generated from a recurrence rule
  created_at         timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  unique (id, user_id),
  foreign key (category_id, user_id) references categories (id, user_id) on delete restrict,
  foreign key (recurrence_rule_id, user_id) references recurrence_rules (id, user_id) on delete restrict,
  check ((status = 'completed') = (completed_at is not null)),
  -- generated occurrences always carry both fields, normal tasks neither
  check ((recurrence_rule_id is null) = (occurrence_date is null))
);
create trigger trg_tasks_updated before update on tasks
  for each row execute function set_updated_at();
create index tasks_user_status_idx on tasks (user_id, status) where deleted_at is null;
create index tasks_user_due_idx on tasks (user_id, due_date) where deleted_at is null;
create unique index tasks_occurrence_key on tasks (recurrence_rule_id, occurrence_date)
  where recurrence_rule_id is not null and deleted_at is null;

create table subtasks (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null references profiles (id) on delete cascade,
  task_id    uuid not null,
  title      text not null check (length(trim(title)) > 0),
  done       boolean not null default false,
  position   integer not null default 0,
  foreign key (task_id, user_id) references tasks (id, user_id) on delete cascade
);
create index subtasks_task_idx on subtasks (task_id);

-- planned time blocks. Separate from tracked time. Overlaps are allowed
-- (the planner warns), the original plan is kept for planned vs actual.
create table task_schedules (
  id                uuid primary key default gen_random_uuid(),
  user_id           uuid not null references profiles (id) on delete cascade,
  task_id           uuid not null,
  start_at          timestamptz not null,
  end_at            timestamptz not null,
  original_start_at timestamptz not null,
  original_end_at   timestamptz not null,
  created_at        timestamptz not null default now(),
  foreign key (task_id, user_id) references tasks (id, user_id) on delete restrict,
  check (end_at > start_at),
  check (original_end_at > original_start_at)
);
create index task_schedules_user_start_idx on task_schedules (user_id, start_at);

-- history of what happened to a task (created, moved, started, completed ...)
create table task_events (
  id         uuid primary key default gen_random_uuid(),
  user_id    uuid not null references profiles (id) on delete cascade,
  task_id    uuid not null,
  event_type text not null,
  data       jsonb not null default '{}',
  created_at timestamptz not null default now(),
  foreign key (task_id, user_id) references tasks (id, user_id) on delete restrict
);
create index task_events_task_idx on task_events (task_id, created_at);

-- ---------------------------------------------------------------------------
-- time tracking
-- ---------------------------------------------------------------------------
-- A work session is one stretch of work. Pause closes it, resume opens a new one.
create table task_sessions (
  id                   uuid primary key default gen_random_uuid(),
  user_id              uuid not null references profiles (id) on delete cascade,
  task_id              uuid not null,
  category_id          uuid not null,   -- snapshot: reports keep the category the work was done under
  started_at           timestamptz not null,
  ended_at             timestamptz,
  source               text not null default 'live' check (source in ('live', 'manual')),
  manual_break_minutes integer not null default 0 check (manual_break_minutes >= 0),
  note                 text,
  created_at           timestamptz not null default now(),
  foreign key (task_id, user_id) references tasks (id, user_id) on delete restrict,
  foreign key (category_id, user_id) references categories (id, user_id) on delete restrict,
  unique (id, user_id, task_id),
  check (ended_at is null or ended_at > started_at),
  check (source = 'live' or ended_at is not null),
  -- no two sessions of one user may overlap in time
  exclude using gist (
    user_id with =,
    tstzrange(started_at, coalesce(ended_at, 'infinity'), '[)') with &&
  )
);
-- at most one running session per user
create unique index task_sessions_one_open on task_sessions (user_id) where ended_at is null;
create index task_sessions_user_start_idx on task_sessions (user_id, started_at);
create index task_sessions_task_idx on task_sessions (task_id);

create table break_sessions (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references profiles (id) on delete cascade,
  task_id         uuid not null,
  task_session_id uuid not null,   -- the work session this break interrupted
  started_at      timestamptz not null,
  ended_at        timestamptz,
  created_at      timestamptz not null default now(),
  foreign key (task_id, user_id) references tasks (id, user_id) on delete restrict,
  -- includes task_id, so a break can only point at a session of the same task
  foreign key (task_session_id, user_id, task_id)
    references task_sessions (id, user_id, task_id) on delete restrict,
  check (ended_at is null or ended_at > started_at),
  exclude using gist (
    user_id with =,
    tstzrange(started_at, coalesce(ended_at, 'infinity'), '[)') with &&
  )
);
create unique index break_sessions_one_open on break_sessions (user_id) where ended_at is null;
create index break_sessions_user_start_idx on break_sessions (user_id, started_at);

-- Work and break time must never overlap each other. The exclusion constraints
-- above cover work vs work and break vs break. This covers work vs break.
-- It takes a per-user advisory lock first, so two requests arriving at the same
-- moment cannot both pass the check. An advisory lock is used instead of locking
-- the profile row because foreign keys already take a share lock on that row, and
-- upgrading it to an exclusive lock makes two simultaneous requests deadlock.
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

create trigger trg_sessions_no_break_overlap
  before insert or update of started_at, ended_at, user_id on task_sessions
  for each row execute function public.prevent_work_break_overlap();
create trigger trg_breaks_no_work_overlap
  before insert or update of started_at, ended_at, user_id on break_sessions
  for each row execute function public.prevent_work_break_overlap();

-- ---------------------------------------------------------------------------
-- habits and goals
-- ---------------------------------------------------------------------------
create table habits (
  id            uuid primary key default gen_random_uuid(),
  user_id       uuid not null references profiles (id) on delete cascade,
  name          text not null check (length(trim(name)) > 0),
  category_id   uuid,
  schedule_days smallint[] not null default '{1,2,3,4,5,6,7}',   -- 1 = Monday ... 7 = Sunday
  archived_at   timestamptz,
  created_at    timestamptz not null default now(),
  unique (id, user_id),
  foreign key (category_id, user_id) references categories (id, user_id) on delete restrict,
  check (cardinality(schedule_days) > 0)
);

create table habit_logs (
  id        uuid primary key default gen_random_uuid(),
  user_id   uuid not null references profiles (id) on delete cascade,
  habit_id  uuid not null,
  log_date  date not null,
  status    text not null default 'done' check (status in ('done', 'skipped')),
  created_at timestamptz not null default now(),
  foreign key (habit_id, user_id) references habits (id, user_id) on delete restrict,
  unique (habit_id, log_date)
);
create index habit_logs_user_date_idx on habit_logs (user_id, log_date);

create table goals (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null references profiles (id) on delete cascade,
  title        text not null check (length(trim(title)) > 0),
  metric_type  text not null check (metric_type in ('tasks_completed', 'hours_logged', 'habit_completions')),
  target_value numeric not null check (target_value > 0),
  start_date   date not null,
  end_date     date not null,
  category_id  uuid,     -- optional: only count this category
  habit_id     uuid,     -- optional: only count this habit
  archived_at  timestamptz,
  created_at   timestamptz not null default now(),
  unique (id, user_id),
  foreign key (category_id, user_id) references categories (id, user_id) on delete restrict,
  foreign key (habit_id, user_id) references habits (id, user_id) on delete restrict,
  check (end_date >= start_date)
);

-- tasks explicitly linked to a goal (optional extra to the category filter)
create table goal_tasks (
  goal_id uuid not null,
  task_id uuid not null,
  user_id uuid not null references profiles (id) on delete cascade,
  primary key (goal_id, task_id),
  foreign key (goal_id, user_id) references goals (id, user_id) on delete cascade,
  foreign key (task_id, user_id) references tasks (id, user_id) on delete cascade
);

-- ---------------------------------------------------------------------------
-- reviews, journal, notifications
-- ---------------------------------------------------------------------------
create table daily_reviews (
  id                 uuid primary key default gen_random_uuid(),
  user_id            uuid not null references profiles (id) on delete cascade,
  review_date        date not null,
  provisional        boolean not null default false,   -- true while a timer was still running
  tasks_total        integer not null default 0,
  tasks_completed    integer not null default 0,
  work_minutes       integer not null default 0,
  break_minutes      integer not null default 0,
  planned_minutes    integer not null default 0,
  score              numeric(5, 2),
  score_breakdown    jsonb not null default '{}',
  weights_used       jsonb not null default '{}',
  formula_version    integer not null default 1,
  observations       jsonb not null default '[]',
  reflection         text,
  generated_at       timestamptz not null default now(),
  updated_at         timestamptz not null default now(),
  unique (user_id, review_date),
  check (score is null or (score >= 0 and score <= 100))
);
create trigger trg_daily_reviews_updated before update on daily_reviews
  for each row execute function set_updated_at();

create table journal_entries (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null references profiles (id) on delete cascade,
  entry_date   date not null,
  mood         smallint check (mood between 1 and 5),
  achievements text,
  challenges   text,
  notes        text,
  created_at   timestamptz not null default now(),
  updated_at   timestamptz not null default now(),
  unique (user_id, entry_date)
);
create trigger trg_journal_entries_updated before update on journal_entries
  for each row execute function set_updated_at();

create table notifications (
  id           uuid primary key default gen_random_uuid(),
  user_id      uuid not null references profiles (id) on delete cascade,
  kind         text not null,
  title        text not null,
  body         text,
  related_type text,
  related_id   uuid,
  dedupe_key   text,     -- stops the same reminder being created twice
  created_at   timestamptz not null default now(),
  read_at      timestamptz,
  unique (user_id, dedupe_key)
);
create index notifications_user_unread_idx on notifications (user_id, created_at desc) where read_at is null;

-- ---------------------------------------------------------------------------
-- row level security: a signed-in user only ever sees their own rows.
-- The API sets the role and the user's claims per request, and this is also
-- what keeps the public Supabase Data API closed to everyone else.
-- ---------------------------------------------------------------------------
do $$
declare t text;
begin
  foreach t in array array[
    'user_preferences', 'categories', 'recurrence_rules', 'tasks', 'subtasks',
    'task_schedules', 'task_events', 'task_sessions', 'break_sessions', 'habits',
    'habit_logs', 'goals', 'goal_tasks', 'daily_reviews', 'journal_entries',
    'notifications'
  ] loop
    execute 'alter table ' || quote_ident(t) || ' enable row level security';
    execute 'create policy ' || quote_ident(t || '_own_rows') || ' on ' || quote_ident(t)
      || ' for all to authenticated'
      || ' using (user_id = (select auth.uid()))'
      || ' with check (user_id = (select auth.uid()))';
  end loop;
end $$;

alter table profiles enable row level security;
create policy profiles_own_row on profiles for all to authenticated
  using (id = (select auth.uid())) with check (id = (select auth.uid()));

-- ---------------------------------------------------------------------------
-- a profile and default preferences are created for every new auth user
-- ---------------------------------------------------------------------------
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles (id) values (new.id) on conflict do nothing;
  insert into public.user_preferences (user_id) values (new.id) on conflict do nothing;
  return new;
end $$;

-- only the database itself may run it (as a trigger), never a client calling it
revoke execute on function public.handle_new_user() from public, anon, authenticated;

create trigger on_auth_user_created after insert on auth.users
  for each row execute function public.handle_new_user();

-- users that already exist (your own account) get theirs now
insert into profiles (id) select id from auth.users on conflict do nothing;
insert into user_preferences (user_id) select id from profiles on conflict do nothing;
