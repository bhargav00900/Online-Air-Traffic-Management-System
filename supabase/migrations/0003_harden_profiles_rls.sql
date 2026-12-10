-- ===========================================================================
-- OATMS - Harden Row Level Security and profile role/status protections.
--
-- Safe to run multiple times via scripts/apply_schema.py or Supabase SQL Editor.
-- Fixes:
--   1. Prevents non-admin authenticated API callers from self-elevating
--      (role -> 'admin') or changing is_active / email / id / auth_provider /
--      password_hash via profiles_update_self.
--   2. Requires active accounts for self-profile updates and operational reads.
--   3. Prevents empty JWT claim matching and removes authenticated access from
--      password_resets.
--   4. Enforces last-admin protection across role changes, deactivation, and
--      deletion, while preserving SQL Editor / backend / admin functionality.
--   5. Adds a partial unique index on alerts(dedupe_key) to prevent concurrent
--      alert scan races from creating duplicate rows.
-- ===========================================================================

-- ---------------------------------------------------------------------------
-- JWT identity helpers (never match null or empty claims)
-- ---------------------------------------------------------------------------
create or replace function public.jwt_email() returns text as $$
    select nullif(lower(coalesce(auth.jwt() ->> 'email', '')), '');
$$ language sql stable set search_path = public;

create or replace function public.jwt_profile_id() returns text as $$
    select replace(nullif(coalesce(
        nullif(current_setting('request.jwt.claim.sub', true), ''),
        auth.jwt() ->> 'sub'
    ), ''), '-', '');
$$ language sql stable set search_path = public;

create or replace function public.is_own_profile(target_id text, target_email text) returns boolean as $$
    select (
        (public.jwt_profile_id() is not null and target_id = public.jwt_profile_id())
        or (public.jwt_email() is not null and lower(coalesce(target_email, '')) = public.jwt_email())
    );
$$ language sql stable set search_path = public;

create or replace function public.is_admin() returns boolean as $$
    select exists (
        select 1
        from public.profiles p
        where public.is_own_profile(p.id, p.email)
          and p.role = 'admin'
          and p.is_active
    );
$$ language sql stable security definer set search_path = public;

create or replace function public.is_active_account() returns boolean as $$
    select exists (
        select 1
        from public.profiles p
        where public.is_own_profile(p.id, p.email)
          and p.is_active
    );
$$ language sql stable security definer set search_path = public;

create or replace function public.profile_immutable_fields_ok(
    target_id text,
    new_role text,
    new_is_active boolean,
    new_email text,
    new_auth_provider text,
    new_password_hash text
) returns boolean as $$
    select exists (
        select 1
        from public.profiles p
        where p.id = target_id
          and p.is_active
          and p.role = new_role
          and p.is_active = new_is_active
          and lower(p.email) = lower(new_email)
          and p.auth_provider = new_auth_provider
          and p.password_hash is not distinct from new_password_hash
    );
$$ language sql stable security definer set search_path = public;

-- ---------------------------------------------------------------------------
-- Trigger protection: block unauthorized elevation/status edits and protect
-- the last active administrator on update or delete.
-- Note: Flask backend and Supabase SQL Editor run as postgres/table owner
-- (never as 'authenticated' or 'anon'), and handle_new_auth_user() runs as
-- SECURITY DEFINER owned by postgres.
-- ---------------------------------------------------------------------------
create or replace function public.guard_profile_role() returns trigger as $$
begin
    if tg_op = 'DELETE' then
        if old.role = 'admin' and old.is_active then
            if (select count(*) from public.profiles where role = 'admin' and is_active and id <> old.id) < 1 then
                raise exception 'At least one administrator must remain';
            end if;
        end if;
        return old;
    end if;

    if new.role not in ('admin', 'controller') then
        raise exception 'Invalid role %', new.role;
    end if;

    if current_user in ('authenticated', 'anon') then
        if not public.is_admin() then
            if tg_op = 'INSERT' then
                raise exception 'Insufficient privilege to create profile';
            end if;
            if not old.is_active then
                raise exception 'Disabled accounts cannot modify profile details';
            end if;
            if new.role is distinct from old.role then
                raise exception 'Only an administrator can change account roles';
            end if;
            if new.is_active is distinct from old.is_active then
                raise exception 'Only an administrator can change account status';
            end if;
            if new.id is distinct from old.id
               or lower(new.email) is distinct from lower(old.email)
               or new.auth_provider is distinct from old.auth_provider
               or new.password_hash is distinct from old.password_hash then
                raise exception 'Protected profile fields cannot be modified';
            end if;
        elsif tg_op = 'UPDATE' and public.is_own_profile(old.id, old.email) then
            if new.role is distinct from old.role then
                raise exception 'You cannot change your own administrator role';
            end if;
            if new.is_active is distinct from old.is_active then
                raise exception 'You cannot change your own account status';
            end if;
        end if;
    end if;

    if tg_op = 'UPDATE' and old.role = 'admin' and old.is_active
       and (new.role <> 'admin' or not new.is_active) then
        if (select count(*) from public.profiles where role = 'admin' and is_active and id <> old.id) < 1 then
            raise exception 'At least one administrator must remain';
        end if;
    end if;

    return new;
end;
$$ language plpgsql set search_path = public;

drop trigger if exists trg_profiles_role on public.profiles;
create trigger trg_profiles_role before insert or update or delete on public.profiles
for each row execute function public.guard_profile_role();

-- ---------------------------------------------------------------------------
-- Hardened RLS policies
-- ---------------------------------------------------------------------------
drop policy if exists profiles_select on public.profiles;
create policy profiles_select on public.profiles for select to authenticated
    using (public.is_own_profile(id, email) or public.is_admin());

drop policy if exists profiles_update_self on public.profiles;
create policy profiles_update_self on public.profiles for update to authenticated
    using (is_active and public.is_own_profile(id, email))
    with check (
        is_active
        and public.is_own_profile(id, email)
        and public.profile_immutable_fields_ok(id, role, is_active, email, auth_provider, password_hash)
    );

drop policy if exists profiles_admin_all on public.profiles;
create policy profiles_admin_all on public.profiles for all to authenticated
    using (public.is_admin()) with check (public.is_admin());

do $$
declare
    t text;
begin
    foreach t in array array[
        'airports', 'runways', 'flights', 'runway_allocations', 'atc_instructions',
        'weather_records', 'notams', 'alerts', 'activity_logs', 'report_history'
    ] loop
        execute format('drop policy if exists %I_read on %I', t, t);
        execute format('create policy %I_read on %I for select to authenticated using (public.is_active_account())', t, t);
        execute format('drop policy if exists %I_write on %I', t, t);
        execute format('create policy %I_write on %I for all to authenticated
                        using (public.is_admin()) with check (public.is_admin())', t, t);
    end loop;
end;
$$;

drop policy if exists user_preferences_own on public.user_preferences;
create policy user_preferences_own on public.user_preferences for all to authenticated
    using (
        exists (
            select 1 from public.profiles p
            where p.id = user_preferences.user_id
              and public.is_own_profile(p.id, p.email)
              and p.is_active
        )
    )
    with check (
        exists (
            select 1 from public.profiles p
            where p.id = user_preferences.user_id
              and public.is_own_profile(p.id, p.email)
              and p.is_active
        )
    );

drop policy if exists password_resets_none on public.password_resets;
create policy password_resets_none on public.password_resets for all to authenticated
    using (false) with check (false);
revoke all on table public.password_resets from authenticated;
revoke all on table public.password_resets from anon;

-- ---------------------------------------------------------------------------
-- Alert dedupe uniqueness (safe against concurrent background/manual scans)
-- ---------------------------------------------------------------------------
drop index if exists ix_alerts_dedupe;
create unique index if not exists ux_alerts_dedupe
    on public.alerts (dedupe_key) where dedupe_key is not null;
