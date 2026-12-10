# OATMS Project Status

Last updated: 10 December 2026
Application version: 1.0.0

---

## 1. Overall status

| Area | Status |
|---|---|
| Core application (pages, modules, CRUD, rules) | ✅ Complete and tested |
| Light and dark themes with persistence | ✅ Complete |
| Welcome animation | ✅ Complete |
| Authentication (local mode) | ✅ Complete and tested |
| Authentication (Supabase mode) | ✅ Live project: sign-up (with confirm email off), trigger, persistence, hardened RLS and role guards verified; ⚠️ email confirmation and recovery email delivery remain unverified |
| Database schema + RLS migration | ✅ Applied to the live project (`0001`, `0002`, `0003`: 13 tables, trigger, hardened RLS policies, partial unique alert index) |
| Supabase TLS | ✅ Encrypted and verified with the pinned Supabase root CA (`certs/prod-ca-2021.crt`) |
| Performance (live project) | ✅ 18-URL benchmark 138.2 s → 13.5–19.1 s; pages 0.15–1.9 s over HTTP; see README §5.2 |
| PDF and CSV reports | ✅ Complete and verified (4-page A4 PDF inspected) |
| Offline pen-drive demo | ✅ Launcher and docs ready |
| Automated tests | ✅ 91/91 local mode (`tests/smoke_test.py`), 52/52 cloud mode (`tests/supabase_mode_test.py`), 15/15 live Postgres RLS (`tests/verify_rls.py`) |
| Cloud deployment (Render + Supabase) | ❌ **Not deployed** — blocked on owner accounts |
| Public URL | ❌ None yet |

---

## 2. Completed functionality

**Presentation**
- Dark and light themes, tokens in `app/static/css/app.css`, persisted per account (`user_preferences.theme`)
  and per browser (`localStorage`), applied before first paint by `theme-boot.js`.
- Welcome overlay (`splash` template + `auth.js`), 2.4 s, once per browser session, skipped for reduced motion.
- Responsive shell: collapsible sidebar with mobile drawer, sticky top bar with local/UTC clocks, alert bell,
  theme switch, user menu.
- Toasts, confirmation dialogs, skeleton loaders, empty states, status pills, KPI cards, SVG charts
  (`charts.js`; no chart library).

**Authentication and authorisation**
- Registration, login (username or Gmail), remember-me, logout, password recovery, reset page.
- Validation messages exactly as specified (username letters+numbers, Gmail only, password 8+ with letter
  and number, password mismatch, duplicate username/email).
- Rate limits: 8 failed sign-ins / 5 min per IP (cleared on success), 10 sign-ups / hour,
  5 recovery requests / 15 min.
- Server-side role enforcement on every request; RLS policies in the Supabase migration.
- CSRF protection on all mutating API calls.
- Cloud mode (`AUTH_MODE=supabase`): sign-up through Supabase Auth, username resolved to email on the server,
  access and refresh tokens kept in the signed session cookie, automatic token refresh, email-confirmation
  gating, disabled accounts refused, password change and recovery through Supabase.
- Profile rows have one owner: the `on_auth_user_created` trigger creates the row, and the backend claims it
  (no second insert, no service_role key).

**Operations**
- Dashboard: 10 database-derived KPIs, 7-day activity chart, arrivals vs departures, status donut,
  runway occupancy, recent flights, instructions, weather, upcoming departures, alerts, system status,
  30-second live refresh.
- Flights: create, read, update, archive, delete (admin), search, filter, sort, pagination, 11 statuses with
  transition rules enforced server-side, per-row status quick-change.
- Arrivals and departures: separate boards on the shared flight table, summary KPIs, filters, next-flights panel.
- Runways: CRUD, status transitions, allocate/release, allocation history table, conflict detection with
  explicit messages and activity logging.
- Radar: canvas sweep, tracks derived from active flights, click selection, track panel, zoom, pause/start,
  reset, reload, "SIMULATION MODE" badge and disclaimer.
- ATC instructions: create, acknowledge/undo, filter, paginate, delete (admin), controller attribution.
- Weather and NOTAM: observation form, history, advisory create/activate/deactivate/delete, simulated labels.
- Alerts: event-driven generation with dedupe keys, auto-resolution, severity filters, read/resolve,
  mark-all-read, notification badge and dropdown.
- Reports: presets and filters, preview, A4 landscape PDF (branding, filter table, summary, repeated headers,
  page numbers, controller name, disclaimer), CSV export, report history.
- Activity log with search, filters and pagination.
- User management: role change, enable/disable, delete, last-admin protection.
- Settings: profile, password, preferences, session information.

---

## 3. Remaining tasks (owner action required)

1. **Re-enable email confirmation and verify confirmation + recovery emails.**
   Re-enable **Confirm email** in Supabase Authentication settings, register/confirm a Gmail account (or test password recovery via `/forgot-password`), and run
   `update profiles set role = 'admin' where username = '<your-username>';` in the Supabase SQL editor if you have not promoted your account yet.
2. **Create a GitHub repository** and push this project.
3. **Create a Render web service** from `render.yaml` and add the environment variables.
4. After the first deploy: register a real account, confirm the Gmail address, sign in, download a PDF,
   promote the account to administrator (SQL in README section 7.4), redeploy and confirm persistence.
5. Update `README.md` section 1 with the verified public URL.
6. Optional: connect a free weather API, move the rate limiter to a shared store, add screenshot gallery.

These steps need the owner's accounts and secrets. They were not done here because creating accounts and
entering credentials is the owner's decision, and no secret values may be requested in chat.

---

## 4. Important technical decisions

| Decision | Reason |
|---|---|
| One Flask service serving HTML + JSON | No front-end build step; simpler free-tier deploy and pen-drive demo |
| Jinja server-rendered pages with small JS modules | Reliable without internet; progressive enhancement via `data-api-form` |
| SQLAlchemy models shared by SQLite and PostgreSQL | Cloud and offline behave identically |
| All timestamps stored as naive UTC | Avoids time-zone drift between SQLite and Postgres |
| Hand-written SVG charts and inline SVG icons | No CDN dependency, offline-safe, full theme control |
| Flask as backend-for-frontend for Supabase Auth | Browser never sees Supabase keys; username login resolved server-side |
| Dual authentication mode (`local` / `supabase`) | Secure offline demo without weakening the cloud path |
| RLS + server-side checks | Defence in depth; backend still authoritative |
| Profile rows created only by the SQL trigger | One writer means no duplicate-row race; the backend claims the row and needs no service_role key |
| ReportLab for PDFs | Reliable multi-page tables with repeated headers, no browser printing |
| Alerts via dedupe keys + auto-resolve | Real event-driven monitoring instead of decorative records |

---

## 5. Deployment status

- Configuration files ready: `render.yaml`, `requirements.txt` (includes gunicorn), `/healthz` probe,
  `wsgi.py`, CSP and cookie settings, `COOKIE_SECURE` flag.
- **No public URL exists yet.** Nothing has been deployed or published.
- Blockers: Supabase project keys, GitHub repository, Render account/authorisation.
- Do not claim deployment success until `https://<app>.onrender.com/healthz` has been verified and a real
  registration/login/PDF cycle has been completed on that URL.

---

## 6. Verification performed

- `tests/smoke_test.py`: 91 checks, 0 failures (auth, pages, CRUD, runway allocation & flight-modal sync, instructions, weather,
  advisories, alerts, PDF/CSV, role enforcement, registration rules, session expiry/lifetime, preferences insert + 12h format, radar escaping, rate-limit spoofing protection, logout, health).
- `tests/supabase_mode_test.py`: 52 checks, 0 failures. Runs `AUTH_MODE=supabase` against
  `tests/stub_supabase.py`, a local stand-in for the Supabase Auth and REST API that also inserts the profile
  row the way the SQL trigger does. Covers: sign-up, single profile row, sign-in by username and by Gmail,
  uniform unknown-user vs wrong-password error messages, token refresh, duplicate username and email,
  email-confirmation gating, disabled accounts, role restriction, recovery call + access-token reset,
  audited password change, the no-trigger fallback and an unreachable service.
- `tests/verify_rls.py`: 15 checks, 0 failures against live Supabase PostgreSQL (inside a rolled-back
  transaction): controller role/status/email self-elevation blocked, active self `full_name` update allowed,
  disabled-account isolation, admin promotion of others + self-demotion block, SQL Editor promotion +
  last-admin protection, and `password_resets` denial.
- PDF inspected with `pypdf`: 4 pages for 46 records, `Page X of Y` on every page, repeated table header on
  pages 2–4, disclaimer on every page, filename `oatms-all-report-YYYYMMDD-HHMM.pdf`.
- Browser checks (local, 5000): welcome animation, login flow, dashboard in dark and light themes, flight
  board, radar rendering with tracks, theme persistence across navigation.
- Live Supabase project (10 December 2026): 15 checks passed. Connection over TLS 1.3 with the pinned
  Supabase root CA, PostgreSQL 17.12, 13 tables, trigger, functions, 13 tables with RLS, demo data seeded,
  sign-up creating exactly one profile row from the `on_auth_user_created` trigger, duplicate e-mail and
  wrong password answered generically, `anon` refused on flight records, `authenticated` able to read
  reference data but unable to delete, reset tokens invisible, invalid role refused, last administrator
  protected, promotion by SQL working, test account removed afterwards.
- Supabase sign-up is rate limited by the project (a few confirmation e-mails per hour by default). A
  repeated test shows the generic "too many attempts" message instead of a new account.
- Not verified: live email confirmation link flow (tested only with confirmation temporarily disabled) and
  real password recovery e-mail delivery, Render hosting, and mobile device testing on physical hardware.
- Bugs found and fixed while exercising cloud mode: duplicate profile row (trigger insert + backend insert),
  unconfirmed-email error shown as a wrong password, disabled accounts able to sign in, access and refresh
  tokens wiped by the session reset, and successful sign-ins counting towards the lockout limit.

---

## 7. How another agent should continue

1. Read this file, then `README.md` sections 3–7.
2. Run `.venv/Scripts/python.exe tests/smoke_test.py` (expect 91 passes),
   `.venv/Scripts/python.exe tests/supabase_mode_test.py` (expect 52 passes), and
   `.venv/Scripts/python.exe tests/verify_rls.py` (expect 15 passes against Postgres). If the venv is missing:
   `py -m venv .venv && .venv\Scripts\python.exe -m pip install -r requirements.txt`.
3. Start locally with `.venv\Scripts\python.exe run.py` and sign in as `admin01 / Oatms2026!`.
4. For cloud work: the owner must supply Supabase/GitHub/Render access. Do not ask for secret values in chat;
   direct the owner to the service dashboards.
5. After a cloud deploy, verify in this order: `/healthz` → `/login` → registration + email confirmation →
   sign-in → dashboard data → flight creation → runway conflict rejection → PDF download → redeploy →
   data still present.
6. Update `README.md` section 1 and this file with the verified URL and any new limitations.
7. Code conventions: blueprints in `app/routes`, business rules in `app/services`, no inline `<script>`
   (CSP), every user-facing string in templates, all SQL through SQLAlchemy, tests extend
   `tests/smoke_test.py`.

### Files to know

```
app/__init__.py            factory, security headers, CSRF, CLI
app/auth.py                sessions, roles, rate limits, Supabase bridge
app/models.py              schema
app/services/runways.py    allocation rules (conflict detection)
app/services/alerts.py     event-driven alert generation
app/services/pdf.py        PDF layout
app/services/reports.py    report queries
app/templates/pages/*.html module pages
app/static/css/app.css     design system
tests/smoke_test.py        end-to-end checks
supabase/migrations/0001_init.sql  PostgreSQL + RLS
supabase/migrations/0003_harden_profiles_rls.sql  Hardened RLS & guards
offline/start.bat          pen-drive launcher
render.yaml                deployment blueprint
```
