# OATMS — Online Air Traffic Management System

**Educational air traffic management simulation** built as a Software Engineering PBL project.
It looks and behaves like a professional airport operations platform: flights, arrivals, departures,
runway allocation with conflict checks, a simulated radar, ATC instructions, weather and NOTAM
advisories, alert monitoring, PDF reports and an audit trail.

> ⚠️ **This application is a simulation for teaching only.**
> All flights, radar tracks, weather values and advisories are fictional.
> Never use OATMS for real aircraft operations, flight planning or air traffic control.

---

## 1. Live deployment

| Item | Value |
|---|---|
| Public URL | **[Open the live OATMS demo](https://online-air-traffic-management-syste.vercel.app/)** — see [Deployment](#7-deployment-supabase--render) |
| Repository | [GitHub repository](https://github.com/bhargav00900/Online-Air-Traffic-Management-System) |
| Cloud database | Supabase PostgreSQL (schema ready in `supabase/migrations/`) |
| Hosting | Vercel (current deployment); Render configuration available in `render.yaml` |

Deployment needs accounts that only the project owner can create (Supabase, GitHub, Render).
Section 7 gives the exact steps.

---

## 2. Feature summary

**Presentation**
- Premium dark "command centre" theme and a polished light theme, switchable anywhere.
- Theme preference is stored on the account (database) and in the browser, so it survives refresh and sign-in.
- 2.4 second radar welcome animation on first visit (skipped afterwards, respects `prefers-reduced-motion`).
- Responsive layout for desktop, laptop, tablet and mobile; accessible focus rings, skip link and ARIA labels.
- Skeleton loaders, toast notifications, confirmation dialogs and empty states.

**Authentication and roles**
- Registration with live validation: username (4–24 chars, letters + numbers), Gmail-only address,
  password strength meter, confirmation field.
- Login with username *or* Gmail address, show/hide password, "remember me" (30 days), rate limiting.
- Generic failure message that never reveals whether an account exists.
- Password recovery (Supabase Auth email recovery in cloud mode; local single-use token in offline mode).
- Roles: `admin` and `controller`. New accounts always start as `controller`.
- Authorisation is enforced in the backend for every request (decorators) and in the database (RLS policies).

**Operations**
- Dashboard with 10 live KPIs, activity chart, arrivals vs departures chart, status donut, runway occupancy,
  recent flights, latest instructions, weather, upcoming departures, alerts and system status.
  All values are computed from database records.
- Flight management: full CRUD, search, filter, sort, pagination, archive, status transitions with
  server-side rules (11 statuses).
- Arrivals and departures boards driven by the same flight table (no duplicated records).
- Runway management: create/edit/delete, status changes, allocation and release, allocation history,
  database-backed conflict detection (same runway, active allocation, 30-minute slot window).
- Radar simulation: animated sweep, moving tracks from active flights, selection panel, zoom, start/pause/reset,
  permanently labelled "SIMULATION MODE".
- ATC instructions: 7 categories, per-flight log, acknowledgement workflow, search and filters.
- Weather and NOTAM: current observation, history, advisory CRUD, activation toggles, clear "simulated" labels.
- Alerts: generated from real events (delay, cancellation, runway closure/maintenance, conflicts, adverse weather,
  missing runway, missing schedule, missing acknowledgement), severity levels, read/resolve, auto-resolve when the
  condition clears.
- Reports: filter preview, branded A4 landscape PDF (repeated headers, page numbers, summary, controller name,
  disclaimer) and CSV export, with report history.
- Activity log: searchable, filterable audit trail of every change.
- User management (admin only): change roles, enable/disable accounts, delete accounts; cannot remove the last
  administrator or change your own role.
- Settings: profile update, password change, theme and time display preferences, session information.

---

## 3. Technology and architecture

```
Browser (server-rendered pages + small JS modules)
        │  HTTPS, signed HttpOnly session cookie, CSRF header
        ▼
Flask application (Python 3.11+, single service)
  ├── routes/        pages + JSON API (blueprints per module)
  ├── auth.py        sessions, roles, rate limiting, Supabase Auth bridge
  ├── services/      statistics, alerts, runway rules, reports, PDF
  ├── models.py      SQLAlchemy schema (shared by SQLite and PostgreSQL)
  └── seed.py        demonstration dataset (idempotent)
        │
        ├── AUTH_MODE=local     → SQLite + scrypt password hashing (offline demo)
        └── AUTH_MODE=supabase  → Supabase PostgreSQL + Supabase Auth (cloud)
```

**Why this shape**
- One Python service serves both HTML and JSON, so there is no separate front-end build step. That keeps the
  Render deployment free-tier friendly and makes the pen-drive demo simple.
- The browser never holds Supabase keys. Flask acts as a small backend-for-frontend: the anon key stays on
  the server, and only a signed session cookie reaches the browser.
- The same SQLAlchemy models drive SQLite and PostgreSQL, so the cloud and offline modes behave identically.
- No external front-end libraries are used: charts are hand-written SVG and icons are inline SVG, so the app
  works with no internet connection after installation.

**Folder map**

```
app/
  __init__.py        application factory, security headers, CSRF, CLI, error pages
  config.py          environment configuration
  models.py          database schema (13 tables)
  db.py              engine and transactional session scope
  auth.py            sessions, roles, password hashing, rate limiting
  supabase_auth.py   Supabase Auth REST client (server side only)
  validators.py      username / Gmail / password / flight-number rules
  routes/            auth, dashboard, flights, runways, radar, atc, weather,
                     alerts, reports, logs, admin, settings
  services/          stats, alerts, runways, reports, pdf, activity
  templates/         layouts, partials, pages, auth, errors, macros
  static/            css/app.css, js/*, img/logo.svg
supabase/migrations/
  0001_init.sql                    PostgreSQL schema, indexes, RLS, triggers
  0002_performance_indexes.sql     Query performance indexes
  0003_harden_profiles_rls.sql     Hardened RLS self-update/status guards & alert dedupe index
offline/             start.bat and offline instructions
tests/smoke_test.py  91-check end-to-end test (local mode)
tests/supabase_mode_test.py  52-check cloud sign-up/sign-in test, tests/stub_supabase.py its stand-in API
tests/verify_rls.py  15-check non-mutating live Postgres RLS verification
render.yaml          Render blueprint
requirements.txt     pinned dependencies
```

---

## 4. Quick start (Windows, local / offline mode)

```bat
:: from the project folder
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run.py
```

Open <http://127.0.0.1:5000>.

Or double-click **`offline\start.bat`** — it creates everything and opens the browser.

### Demonstration accounts (seeded)

| Role | Username | Email | Password |
|---|---|---|---|
| Administrator | `admin01` | `oatms.admin@gmail.com` | `Oatms2026!` |
| ATC Controller | `ctrl2026` | `oatms.controller@gmail.com` | `Oatms2026!` |
| ATC Controller | `tower42` | `oatms.tower@gmail.com` | `Oatms2026!` |

Change these before any real use. They are demonstration accounts with fictional data.

### Useful commands

```bat
.venv\Scripts\python.exe -m flask --app wsgi seed          :: seed if the database is empty
.venv\Scripts\python.exe -m flask --app wsgi seed --force  :: reload demo records (keeps user accounts)
.venv\Scripts\python.exe -m flask --app wsgi create-admin <username> <email> "Full Name"
.venv\Scripts\python.exe tests/smoke_test.py               :: 91-check end-to-end test
.venv\Scripts\python.exe tests/supabase_mode_test.py       :: 52-check Supabase mode test
.venv\Scripts\python.exe tests/verify_rls.py               :: 15-check live Postgres RLS test
.venv\Scripts\python.exe scripts/apply_schema.py           :: apply all SQL migrations
.venv\Scripts\python.exe scripts/check_supabase.py         :: check a real Supabase project
```

---

## 5. Configuration

Copy `.env.example` to `.env` and fill in your own values. `.env` is git-ignored.

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Session signing key (Render can generate one) |
| `AUTH_MODE` | `local` (SQLite + scrypt) or `supabase` (Postgres + Supabase Auth) |
| `DATABASE_URL` | `sqlite:///instance/oatms.db` or the Supabase Postgres connection string |
| `SUPABASE_URL` | `https://<project-ref>.supabase.co` |
| `SUPABASE_ANON_KEY` | Public anon key (server side only in this design) |
| `APP_BASE_URL` | Public URL, used for recovery links |
| `COOKIE_SECURE` | `1` on HTTPS deployments |
| `SEED_DEMO_DATA` | `1` to load the fictional dataset on first start |
| `PG_SSL_VERIFY` | `1` (default) checks the database certificate; `0` only if a proxy breaks TLS |
| `PG_SSL_CA_BUNDLE` | Optional path to another CA file. Default: `certs/prod-ca-2021.crt` |
| `MONITOR_ENABLED` | `1` (default) runs the alert scan in a background thread; `0` turns it off |
| `PROXY_FIX_COUNT` | Trusted reverse-proxy hop count (`1` on Render, `0` locally) |

### 5.1 Test the settings against your own Supabase project

Fill in `.env` (never commit it), then run:

```bat
.venv\Scripts\python.exe scripts/apply_schema.py     :: create the tables, triggers and policies
.venv\Scripts\python.exe scripts/check_supabase.py   :: check every setting
```

`apply_schema.py` runs `supabase/migrations/*.sql` statement by statement. It is safe to run again.
`check_supabase.py` checks the connection, the TLS certificate, the 13 tables, the sign-up trigger,
Row Level Security and the Supabase Auth key, and prints every value masked. Fix any FAIL line and run it
again.

**TLS.** The pooler certificate is signed by Supabase's own root CA, which is not in the public trust
stores. `certs/prod-ca-2021.crt` is that public root (no private key), and `app/db.py` uses it for the
`verify-full` check of the driver (libpq, `sslmode=verify-full` and `sslrootcert`). Chain, host name and
date checks stay on. If Supabase rotates the root, download the new file from **Database Settings → SSL
Configuration** and replace it.

**Driver.** `requirements.txt` installs `psycopg` (binary). It sends a query with its parameters in one
network round trip. `pg8000` stays as a fallback and needs three round trips, which made every page slow
against a remote pooler. `app/config.py` picks `psycopg` when it is installed, so the offline SQLite
mode is not affected.

### 5.2 Performance

Measure the pages with the test client, which uses the same code path as the browser:

```bat
.venv\Scripts\python.exe scripts/benchmark.py
```

The script signs in as the first active administrator and prints the time, the number of SQL statements
and the number of new connections for each page.

Measured on 10 December 2026 against the live Supabase project from a Windows PC in Asia
(pooler `aws-1-ap-northeast-1`, round trip about 150 ms):

| Page | Before | After (3 runs) |
|---|---|---|
| `/dashboard` | 29.1 s (59 queries) | 1.3–2.8 s (8 queries) |
| `/alerts` | 24.7 s (45 queries) | 0.8–1.1 s (4 queries) |
| `/flights` | 7.6 s (11 queries) | 0.9–1.6 s (6 queries) |
| `/reports` | 7.0 s (8 queries) | 1.3–1.9 s (6 queries) |
| `/settings` | 6.9 s (5 queries) | 0.15 s (1 query) |
| All 18 measured URLs | 138.2 s (211 queries) | 13.5–19.1 s (81 queries) |

The link to Supabase is the limit now: one query with parameters costs one round trip of about 150 ms,
and the time varies with the network. A page that reads six tables needs about one second.

What changed:

- One pooled connection per request (read and write are separate), no pre-ping on every checkout, small
  pools that fit the pooler client limit.
- The dashboard built its payload twice; now it builds it once, and derives the status, recent and
  upcoming lists from the flights it already loaded.
- The layout loads the profile, the preferences and the unread alert count in one query.
- The alert scan no longer runs one query per flight and per runway. It runs in a background thread every
  20 seconds; the Scan buttons still run it at once.
- Reads use autocommit, so a read is one round trip instead of three (BEGIN, query, COMMIT).
- Indexes for the archived/updated flight list, unread alerts, pending instructions and report history
  (`supabase/migrations/0002_performance_indexes.sql`).
- The Supabase Auth client reuses one HTTPS connection (no new TLS handshake per sign-in).

Authentication, role checks, RLS and TLS verification are unchanged.

**Sign-up e-mail limit.** A new Supabase project sends only a few confirmation messages per hour. During a
demo, raise the limit in **Authentication → Rate Limits**, or turn off **Confirm email** for the pen-drive
run.

---

## 6. Database

13 tables, all with primary keys, foreign keys, checks, indexes and timestamps:

| Table | Purpose | Main relationships |
|---|---|---|
| `profiles` | Non-secret account data and role | parent of most records |
| `airports` | Reference airport list | used by flight route codes |
| `flights` | Central flight record | `runway_id` → runways, `created_by` → profiles |
| `runways` | Simulated runway state | `assigned_flight_id` → flights (logical) |
| `runway_allocations` | Allocation history | runway, flight, controller |
| `atc_instructions` | Instruction log | flight, controller |
| `weather_records` | Observations | `recorded_by` → profiles |
| `notams` | Simulated advisories | `created_by` → profiles |
| `alerts` | Generated alerts | optional `flight_id` |
| `activity_logs` | Audit trail | actor id + name |
| `report_history` | Generated reports | `generated_by` → profiles |
| `user_preferences` | Theme and time display | 1:1 with profiles |
| `password_resets` | Offline recovery tokens (hashed) | profiles |

All timestamps are stored as **UTC** (naive) in both SQLite and PostgreSQL, so the cloud and offline
modes produce the same values. Foreign keys use `ON DELETE SET NULL`/`CASCADE` where appropriate.
Supabase additionally has Row Level Security, role/status guards and an `updated_at` trigger
(`supabase/migrations/0001_init.sql` and `0003_harden_profiles_rls.sql`).

---

## 7. Deployment (Supabase + Render)

You need three free accounts: **Supabase**, **GitHub** and **Render**. Do not paste secrets into chat;
enter them only in the service dashboards.

### 7.1 Supabase (database + auth)

1. Create a project at <https://supabase.com/dashboard> (free tier). Save the database password.
2. Apply the schema. Either run `.venv\Scripts\python.exe scripts/apply_schema.py` locally, or open
   **SQL Editor → New query** and run `supabase/migrations/0001_init.sql`,
   `0002_performance_indexes.sql` and `0003_harden_profiles_rls.sql` in order.
3. **Project Settings → Database → Connection string → Session pooler / URI.** Copy it and convert it to
   the form `postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`.
   This becomes `DATABASE_URL`.
4. **Project Settings → API**: copy the Project URL (`SUPABASE_URL`) and the anon key (`SUPABASE_ANON_KEY`).
   The service_role key is not needed — the trigger in the SQL file creates the profile rows.
5. **Authentication → URL Configuration**: set *Site URL* to your Render URL, and add
   `<render-url>/reset-password` plus `<render-url>/**` to *Redirect URLs*.
6. **Authentication → Providers → Email**: enable email + password. Email confirmation can stay on
   (recommended) — registration then asks the user to confirm the Gmail address.

### 7.2 GitHub

```bat
git init
git add .
git commit -m "OATMS: educational air traffic management simulation"
git branch -M main
git remote add origin https://github.com/<you>/<repo>.git
git push -u origin main
```

`.env` and `instance/*.db` are ignored, so no secrets are committed.

### 7.3 Render

**Option A — Blueprint (recommended)**

1. Render dashboard → **New → Blueprint** → connect the repository. `render.yaml` is detected.
2. Fill the `sync: false` variables: `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY` and
   `APP_BASE_URL` (your Render URL, e.g. `https://oatms.onrender.com`).
3. Apply. Build command: `pip install -r requirements.txt`;
   start command: `gunicorn wsgi:app --workers 1 --threads 8 --timeout 90 --bind 0.0.0.0:$PORT`.

**Option B — manual web service**

- Runtime: Python 3.12 · Plan: Free · Health check path: `/healthz`
- Build: `pip install -r requirements.txt`
- Start: `gunicorn wsgi:app --workers 1 --threads 8 --timeout 90 --bind 0.0.0.0:$PORT`
- Environment: the variables from the table above, with `AUTH_MODE=supabase`, `COOKIE_SECURE=1` and `PROXY_FIX_COUNT=1`.

### 7.4 After the first deploy

1. Open `https://<app>.onrender.com/healthz` → must return `{"status":"ok"}`.
2. Open `/login`; the demo seed runs on the first start if `SEED_DEMO_DATA=1`.
3. Register a real account, confirm the Gmail message, sign in, download a PDF.
4. Promote that account to administrator with the Supabase SQL editor:
   ```sql
   update profiles set role = 'admin' where username = '<your-username>';
   ```
5. Redeploy once and confirm that flights and instructions are still present (data lives in Supabase).

Free Render services sleep after inactivity; the first request can take ~30 s.

---

### Vercel with an existing Supabase database

Vercel loads the Flask application from `wsgi.py`. Use the existing migrated Supabase
database and set `DATABASE_URL`, `SUPABASE_URL`, `SUPABASE_ANON_KEY`, a stable private
`SECRET_KEY`, and `APP_BASE_URL` (the public HTTPS origin) in Vercel. Set
`AUTH_MODE=supabase` and keep database TLS verification enabled. Include the deployed
origin and its recovery redirect in Supabase Authentication URL Configuration.

When Vercel sets `VERCEL=1`, startup skips schema creation, demonstration seeding and
the background thread. Flask uses the runtime temporary directory (`/tmp` on Vercel)
for scratch space. Persistent records stay in PostgreSQL. Alert scans run on dashboard
and alerts page visits, on notification polls while a user has the site open, and on
manual scans. No scan runs while the app is idle. The Flask rate limiter is per function
instance. Check `/healthz` for database connectivity and `/login` for the sign-in page.

## 8. Offline demonstration (pen drive)

See [`offline/README.md`](offline/README.md). Short version:

1. Before the demo, on any machine with internet: run `offline\start.bat` once and let it install
   dependencies into `.venv`, then sign in to confirm it works.
2. Copy the whole folder (including `.venv` and `instance\oatms.db`) to the pen drive.
3. At college, run `offline\start.bat`. No internet is needed.

Offline limitations are documented in that file (no Supabase email verification/recovery emails,
no cross-device sync, weather is simulated).

---

## 9. Testing summary

`tests/smoke_test.py` runs 91 automated checks against a throwaway database:

- login page, CSRF token, wrong password, generic error message, admin login, session identity
- all 13 authenticated pages return 200 with no template errors
- dashboard statistics and chart series come from the database
- flight create / duplicate rejection / route validation / update / status transition rules
- runway conflict rejection, successful allocation, release, runway creation
- instruction create + acknowledgement
- weather observation, advisory creation, duplicate reference rejection
- alert scan, alert generation, valid severities, resolve
- PDF (content type, `%PDF` header, page count, filename) and CSV export
- controller cannot open admin pages, cannot call admin APIs, cannot delete flights
- registration rules: short username, non-Gmail address, duplicate username, weak password, valid signup,
  default role, admin page blocked
- logout invalidates the session, health endpoint

Current result: **91 passed, 0 failed**. The generated PDF was also inspected: 4 A4 pages, repeated table
headers, `Page X of Y` on every page, disclaimer on every page.

`tests/supabase_mode_test.py` runs the cloud path (`AUTH_MODE=supabase`) against `tests/stub_supabase.py`,
a local stand-in for the Supabase Auth and REST API that also inserts the profile row the way the SQL trigger
does. It covers sign-up, the single profile row, sign-in by username and Gmail, token refresh, duplicate
username and email, email confirmation, disabled accounts, role restriction, recovery, password change, the
fallback when the trigger is missing, and an unreachable service.

Current result: **52 passed, 0 failed**.

`tests/verify_rls.py` runs 15 non-mutating checks against live PostgreSQL inside a rolled-back transaction,
confirming non-admin self-elevation/status blocks, disabled-account isolation, admin controls, and
`password_resets` denial. Current result: **15 passed, 0 failed**.

Manual checks done in the browser: welcome animation, dark/light theme switching with persistence,
login, dashboard rendering and charts, flight table, and the radar page (sweep, tracks, zoom, controls).

---

## 10. Security notes

- Sessions are signed HttpOnly cookies (`SameSite=Lax`, `Secure` when `COOKIE_SECURE=1`).
- CSRF token required on every mutating API request; logout validates it too.
- SQL is built through SQLAlchemy (parameterised), never by string concatenation.
- All user text is escaped by Jinja (HTML context) or by explicit escaping wherever the browser
  builds markup (`app.js`, `flights.js`, `charts.js`, `radar.js`).
- A strict Content-Security-Policy is sent with every response (`script-src 'self'`, no inline scripts).
- Login and registration are rate limited per IP (`PROXY_FIX_COUNT` resolves the real client IP behind Render's proxy without trusting client-spoofed `X-Forwarded-For` headers); recovery requests are limited too.
- Login failures are generic and take the same path for unknown users and wrong passwords.
- Roles are enforced server-side (`@login_required`, `@admin_required`) and in the database (RLS).
- Secrets come from environment variables; the Supabase key never reaches the browser.
- No service_role key is used anywhere in the build.
- Passwords are never stored in application tables in Supabase mode; in local mode only scrypt hashes.

---

## 11. Known limitations

- Radar is a **simulation**, not surveillance. Positions are derived from flight records.
- Weather is simulated. No live aviation weather feed is integrated (a free feed could be added later).
- The rate limiter is in-process (`render.yaml` uses `--workers 1 --threads 8` so all threads on a Render instance share counters; with several Render instances it would need shared storage).
- Supabase mode is verified against a live project for schema, TLS, hardened RLS (`0003_harden_profiles_rls.sql`),
  sign-up (tested with email confirmation temporarily disabled), and role guards. Email confirmation link
  delivery and live password recovery emails remain unverified.
- Email verification and recovery emails exist only in Supabase mode. In offline mode the recovery link
  is written to the server log and `instance/recovery_links.txt` instead of being emailed.
- Free Render instances sleep; the first request after idle is slow.

---

## 12. Viva explanation (short)

> OATMS is a Flask application that simulates airport operations. A single relational schema stores
> flights, runways, allocations, instructions, weather, advisories, alerts and an audit log. The same
> models run on SQLite for the offline demo and on Supabase PostgreSQL for the cloud version.
> Authentication uses Supabase Auth in the cloud and scrypt hashing locally, with role-based access
> checked on the server and reinforced by Row Level Security. Runway allocation demonstrates a real
> business rule: before a runway is assigned, the server checks the runway state and a 30-minute slot
> window, and rejects conflicts. Alerts are derived from these events rather than hardcoded. Reports are
> generated with ReportLab as multi-page A4 PDFs with repeated headers and page numbers. The UI has a
> dark and light theme, is responsive, and the project includes a 66-check automated test suite and a
> documented offline deployment for the demonstration.

---

## Git

The repository starts with one checkpoint commit. Suggested next commits:

```bat
git add .
git commit -m "feat: add <change>"
```
