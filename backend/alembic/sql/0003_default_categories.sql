-- Every user starts with the six categories from the wireframes.
create or replace function public.seed_default_categories(p_user uuid) returns void
language sql set search_path = '' as $$
  insert into public.categories (user_id, name, color, icon) values
    (p_user, 'Education', '#2F5BFF', 'book'),
    (p_user, 'Business', '#F59E0B', 'briefcase'),
    (p_user, 'Personal', '#8B5CF6', 'user'),
    (p_user, 'Health and Fitness', '#1FA67A', 'heart'),
    (p_user, 'Leisure', '#EC4899', 'music'),
    (p_user, 'Other', '#64748B', 'dots')
  on conflict do nothing;
$$;
revoke execute on function public.seed_default_categories(uuid) from public, anon, authenticated;

create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = '' as $$
begin
  insert into public.profiles (id) values (new.id) on conflict do nothing;
  insert into public.user_preferences (user_id) values (new.id) on conflict do nothing;
  perform public.seed_default_categories(new.id);
  return new;
end $$;

-- users that exist already (your own account) and have no categories yet
select public.seed_default_categories(p.id)
from public.profiles p
where not exists (select 1 from public.categories c where c.user_id = p.id);
