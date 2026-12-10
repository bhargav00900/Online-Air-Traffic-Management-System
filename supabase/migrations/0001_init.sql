-- ===========================================================================
-- OATMS - Online Air Traffic Management System (educational simulation)
-- Supabase / PostgreSQL schema, indexes, policies and triggers.
--
-- Run this file once in the Supabase SQL editor (or with `supabase db push`).
-- All timestamps are stored as UTC, without time zone, to match the application.
-- The Flask backend connects with the database password (server side only).
-- Row Level Security is defence in depth for any direct Supabase API access.
-- ===========================================================================

create extension if not exists pgcrypto;

-- ---------------------------------------------------------------------------
-- Tables
-- ---------------------------------------------------------------------------
create table if not exists profiles (
    id              text primary key default replace(gen_random_uuid()::text, '-', ''),
    username        varchar(24) not null unique,
    email           varchar(255) not null unique,
    full_name       varchar(120) not null,
    role            varchar(20) not null default 'controller' check (role in ('admin', 'controller')),
    password_hash   varchar(255),                 -- used only in offline/local auth mode
    auth_provider   varchar(20) not null default 'supabase',
    is_active       boolean not null default true,
    last_login_at   timestamp,
    created_at      timestamp not null default (now() at time zone 'utc'),
    updated_at      timestamp not null default (now() at time zone 'utc')
);

create table if not exists airports (
    id          text primary key default replace(gen_random_uuid()::text, '-', ''),
    icao        varchar(4) not null unique,
    iata        varchar(3) not null,
    name        varchar(120) not null,
    city        varchar(80) not null,
    country     varchar(80) not null,
    created_at  timestamp not null default (now() at time zone 'utc')
);

create table if not exists runways (
    id                 text primary key default replace(gen_random_uuid()::text, '-', ''),
    ident              varchar(10) not null unique,
    length_m           integer not null default 3000 check (length_m between 500 and 6000),
    width_m            integer not null default 45 check (width_m between 20 and 100),
    surface            varchar(30) not null default 'Asphalt',
    ils_equipped       boolean not null default true,
    status             varchar(20) not null default 'available'
                       check (status in ('available', 'reserved', 'occupied', 'maintenance', 'closed')),
    assigned_flight_id text,
    allocated_at       timestamp,
    remarks            text,
    created_at         timestamp not null default (now() at time zone 'utc'),
    updated_at         timestamp not null default (now() at time zone 'utc')
);

create table if not exists flights (
    id                  text primary key default replace(gen_random_uuid()::text, '-', ''),
    flight_no           varchar(10) not null unique,
    airline             varchar(80) not null,
    aircraft_type       varchar(40) not null default 'A320',
    origin              varchar(8) not null,
    destination         varchar(8) not null,
    direction           varchar(12) not null default 'departure' check (direction in ('arrival', 'departure')),
    scheduled_departure timestamp,
    scheduled_arrival   timestamp,
    actual_departure    timestamp,
    actual_arrival      timestamp,
    runway_id           text references runways (id) on delete set null,
    gate                varchar(10),
    altitude_ft         integer not null default 0 check (altitude_ft between 0 and 60000),
    speed_kts           integer not null default 0 check (speed_kts between 0 and 900),
    status              varchar(20) not null default 'scheduled' check (status in (
                            'scheduled', 'boarding', 'taxiing', 'departed', 'in_air', 'approaching',
                            'landing', 'landed', 'delayed', 'cancelled', 'diverted')),
    remarks             text,
    archived            boolean not null default false,
    is_demo             boolean not null default true,
    created_by          text references profiles (id) on delete set null,
    created_at          timestamp not null default (now() at time zone 'utc'),
    updated_at          timestamp not null default (now() at time zone 'utc'),
    constraint flights_route_check check (origin <> destination)
);

create table if not exists runway_allocations (
    id                text primary key default replace(gen_random_uuid()::text, '-', ''),
    runway_id         text not null references runways (id) on delete cascade,
    flight_id         text not null references flights (id) on delete cascade,
    allocated_by      text references profiles (id) on delete set null,
    allocated_by_name varchar(120),
    allocated_at      timestamp not null default (now() at time zone 'utc'),
    released_at       timestamp,
    status            varchar(20) not null default 'active' check (status in ('active', 'released')),
    remarks           text
);

create table if not exists atc_instructions (
    id              text primary key default replace(gen_random_uuid()::text, '-', ''),
    flight_id       text not null references flights (id) on delete cascade,
    controller_id   text references profiles (id) on delete set null,
    controller_name varchar(120),
    category        varchar(40) not null default 'general' check (category in (
                        'departure_clearance', 'landing_clearance', 'hold_position',
                        'runway_assignment', 'taxi_instruction', 'standby', 'general')),
    instruction     text not null,
    remarks         text,
    acknowledged    boolean not null default false,
    acknowledged_at timestamp,
    created_at      timestamp not null default (now() at time zone 'utc'),
    updated_at      timestamp not null default (now() at time zone 'utc')
);

create table if not exists weather_records (
    id             text primary key default replace(gen_random_uuid()::text, '-', ''),
    airport_code   varchar(8) not null default 'PBLX',
    temperature_c  double precision not null default 24 check (temperature_c between -60 and 60),
    wind_speed_kt  integer not null default 8 check (wind_speed_kt between 0 and 200),
    wind_direction integer not null default 270 check (wind_direction between 0 and 360),
    visibility_km  double precision not null default 10 check (visibility_km between 0 and 100),
    humidity_pct   integer not null default 55 check (humidity_pct between 0 and 100),
    pressure_hpa   integer not null default 1013 check (pressure_hpa between 850 and 1100),
    conditions     varchar(60) not null default 'Clear',
    advisory       text,
    source         varchar(20) not null default 'simulated' check (source in ('simulated', 'api')),
    observed_at    timestamp not null default (now() at time zone 'utc'),
    recorded_by    text references profiles (id) on delete set null,
    created_at     timestamp not null default (now() at time zone 'utc')
);

create table if not exists notams (
    id            text primary key default replace(gen_random_uuid()::text, '-', ''),
    airport_code  varchar(8) not null default 'PBLX',
    reference     varchar(24) not null unique,
    category      varchar(40) not null default 'general',
    severity      varchar(20) not null default 'info' check (severity in ('info', 'warning', 'critical')),
    body          text not null,
    starts_at     timestamp not null default (now() at time zone 'utc'),
    ends_at       timestamp,
    is_active     boolean not null default true,
    created_by    text references profiles (id) on delete set null,
    created_at    timestamp not null default (now() at time zone 'utc'),
    updated_at    timestamp not null default (now() at time zone 'utc')
);

create table if not exists alerts (
    id          text primary key default replace(gen_random_uuid()::text, '-', ''),
    severity    varchar(20) not null default 'info' check (severity in ('info', 'warning', 'critical')),
    category    varchar(40) not null default 'operations',
    title       varchar(140) not null,
    message     text not null,
    flight_id   text references flights (id) on delete cascade,
    dedupe_key  varchar(160),
    status      varchar(20) not null default 'open' check (status in ('open', 'resolved')),
    is_read     boolean not null default false,
    created_at  timestamp not null default (now() at time zone 'utc'),
    resolved_at timestamp,
    resolved_by varchar(120)
);

create table if not exists activity_logs (
    id          text primary key default replace(gen_random_uuid()::text, '-', ''),
    actor_id    text,
    actor_name  varchar(120) not null default 'system',
    action      varchar(80) not null,
    entity_type varchar(40) not null,
    entity_id   varchar(60),
    details     text,
    created_at  timestamp not null default (now() at time zone 'utc')
);

create table if not exists report_history (
    id                text primary key default replace(gen_random_uuid()::text, '-', ''),
    generated_by      text references profiles (id) on delete set null,
    generated_by_name varchar(120) not null,
    report_type       varchar(40) not null,
    filters_json      text,
    record_count      integer not null default 0,
    filename          varchar(160) not null,
    created_at        timestamp not null default (now() at time zone 'utc')
);

create table if not exists user_preferences (
    user_id        text primary key references profiles (id) on delete cascade,
    theme          varchar(10) not null default 'dark' check (theme in ('dark', 'light')),
    time_format    varchar(10) not null default '24h' check (time_format in ('24h', '12h')),
    timezone_label varchar(60) not null default 'UTC',
    email_alerts   boolean not null default false,
    updated_at     timestamp not null default (now() at time zone 'utc')
);

create table if not exists password_resets (
    id         text primary key default replace(gen_random_uuid()::text, '-', ''),
    user_id    text not null references profiles (id) on delete cascade,
    token_hash varchar(128) not null unique,
    expires_at timestamp not null,
    used_at    timestamp,
    created_at timestamp not null default (now() at time zone 'utc')
);

-- ---------------------------------------------------------------------------
-- Indexes
-- ---------------------------------------------------------------------------
create index if not exists ix_flights_status on flights (status);
create index if not exists ix_flights_direction on flights (direction);
create index if not exists ix_flights_scheduled_departure on flights (scheduled_departure);
create index if not exists ix_flights_runway on flights (runway_id);
create index if not exists ix_alloc_runway_status on runway_allocations (runway_id, status);
create index if not exists ix_atc_flight on atc_instructions (flight_id);
create index if not exists ix_alerts_status on alerts (status);
create index if not exists ix_alerts_dedupe on alerts (dedupe_key);
create index if not exists ix_activity_created on activity_logs (created_at);
create unique index if not exists ux_profiles_username_lower on profiles (lower(username));
create unique index if not exists ux_profiles_email_lower on profiles (lower(email));

-- ---------------------------------------------------------------------------
-- updated_at trigger
-- ---------------------------------------------------------------------------
create or replace function touch_updated_at() returns trigger as $$
begin
    new.updated_at = (now() at time zone 'utc');
    return new;
end;
$$ language plpgsql;

do $$
declare
    t text;
begin
    foreach t in array array['profiles', 'runways', 'flights', 'atc_instructions', 'notams'] loop
        execute format('drop trigger if exists trg_%s_touch on %I', t, t);
        execute format('create trigger trg_%s_touch before update on %I
                        for each row execute function touch_updated_at()', t, t);
    end loop;
end;
$$;

-- ---------------------------------------------------------------------------
-- Role protection: never allow self-elevation or removal of the last admin
-- ---------------------------------------------------------------------------
create or replace function guard_profile_role() returns trigger as $$
begin
    if new.role not in ('admin', 'controller') then
        raise exception 'Invalid role %', new.role;
    end if;
    if tg_op = 'UPDATE' and old.role = 'admin' and new.role <> 'admin' then
        if (select count(*) from profiles where role = 'admin' and is_active) <= 1 then
            raise exception 'At least one administrator must remain';
        end if;
    end if;
    return new;
end;
$$ language plpgsql;

drop trigger if exists trg_profiles_role on profiles;
create trigger trg_profiles_role before insert or update on profiles
for each row execute function guard_profile_role();

-- ---------------------------------------------------------------------------
-- Create the profile row for every new Supabase Auth user.
-- This trigger is the only owner of profile creation. The Flask backend finds
-- the new row by its auth user id and claims it (username, full name, role);
-- it never inserts a second row and needs no service_role key.
-- ---------------------------------------------------------------------------
create or replace function public.handle_new_auth_user() returns trigger as $$
begin
    insert into public.profiles (id, username, email, full_name, role, auth_provider)
    values (
        replace(new.id::text, '-', ''),
        coalesce(
            nullif(new.raw_user_meta_data ->> 'username', ''),
            'user' || substr(replace(new.id::text, '-', ''), 1, 8)
        ),
        lower(new.email),
        coalesce(nullif(new.raw_user_meta_data ->> 'full_name', ''), 'ATC Controller'),
        'controller',
        'supabase'
    )
    on conflict do nothing;
    return new;
end;
$$ language plpgsql security definer set search_path = public;

drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created
after insert on auth.users
for each row execute function public.handle_new_auth_user();

-- ---------------------------------------------------------------------------
-- Row Level Security (defence in depth)
-- The Flask backend connects as the database owner and enforces authorisation
-- in application code. These policies protect direct Supabase API access.
-- ---------------------------------------------------------------------------
create or replace function public.is_admin() returns boolean as $$
    select exists (
        select 1 from public.profiles p
        where p.email = lower(coalesce(auth.jwt() ->> 'email', '')) and p.role = 'admin' and p.is_active
    );
$$ language sql stable security definer set search_path = public;

do $$
declare
    t text;
begin
    foreach t in array array[
        'profiles', 'airports', 'runways', 'flights', 'runway_allocations', 'atc_instructions',
        'weather_records', 'notams', 'alerts', 'activity_logs', 'report_history',
        'user_preferences', 'password_resets'
    ] loop
        execute format('alter table %I enable row level security', t);
    end loop;
end;
$$;

-- Profiles: a user may read and update their own row; admins see everything.
drop policy if exists profiles_select on profiles;
create policy profiles_select on profiles for select to authenticated
    using (email = lower(coalesce(auth.jwt() ->> 'email', '')) or public.is_admin());

drop policy if exists profiles_update_self on profiles;
create policy profiles_update_self on profiles for update to authenticated
    using (email = lower(coalesce(auth.jwt() ->> 'email', '')))
    with check (email = lower(coalesce(auth.jwt() ->> 'email', '')));

drop policy if exists profiles_admin_all on profiles;
create policy profiles_admin_all on profiles for all to authenticated
    using (public.is_admin()) with check (public.is_admin());

-- Operational tables: authenticated read, administrator write.
do $$
declare
    t text;
begin
    foreach t in array array[
        'airports', 'runways', 'flights', 'runway_allocations', 'atc_instructions',
        'weather_records', 'notams', 'alerts', 'activity_logs', 'report_history'
    ] loop
        execute format('drop policy if exists %I_read on %I', t, t);
        execute format('create policy %I_read on %I for select to authenticated using (true)', t, t);
        execute format('drop policy if exists %I_write on %I', t, t);
        execute format('create policy %I_write on %I for all to authenticated
                        using (public.is_admin()) with check (public.is_admin())', t, t);
    end loop;
end;
$$;

-- Preferences: own row only.
drop policy if exists user_preferences_own on user_preferences;
create policy user_preferences_own on user_preferences for all to authenticated
    using (user_id in (select id from profiles where email = lower(coalesce(auth.jwt() ->> 'email', ''))))
    with check (user_id in (select id from profiles where email = lower(coalesce(auth.jwt() ->> 'email', ''))));

-- Password reset tokens are never exposed through the API.
drop policy if exists password_resets_none on password_resets;
create policy password_resets_none on password_resets for select to authenticated using (false);

-- Grants for signed-in API users. Row Level Security still decides which rows
-- each person may see or change; without these grants the policies never run.
grant usage on schema public to authenticated;
grant select, insert, update, delete on all tables in schema public to authenticated;
alter default privileges in schema public grant select, insert, update, delete on tables to authenticated;

-- Remove default grants from anonymous visitors. They get nothing at all.
revoke all on all tables in schema public from anon;
revoke all on all sequences in schema public from anon;

-- ---------------------------------------------------------------------------
-- Seed data is loaded by the application (app/seed.py) so that the same
-- demonstration dataset works on SQLite and PostgreSQL:
--   flask --app wsgi seed
-- ---------------------------------------------------------------------------
