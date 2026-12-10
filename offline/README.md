# OATMS offline demonstration (pen drive)

This configuration runs OATMS on your own computer with a local SQLite database.
It needs **no internet connection** at demonstration time, provided the dependencies were installed
before you left home.

> Educational simulation only. All flights, radar tracks and advisories are fictional.

---

## 1. Prepare before the demonstration (once, with internet)

1. Copy the whole project folder to your computer (not the pen drive yet).
2. Double-click `offline\start.bat`.
   It creates `.venv`, installs `requirements.txt`, creates a local `.env` with a random session key,
   seeds the fictional dataset and opens <http://127.0.0.1:5000>.
3. Sign in to confirm:
   - `admin01` / `Oatms2026!` (administrator)
   - `ctrl2026` / `Oatms2026!` (ATC controller)
4. Close the window (or press Ctrl+C) to stop the server.

## 2. Copy to the pen drive

Copy the entire folder, including:

- `.venv\` (the prepared Python environment)
- `instance\oatms.db` (the local database with the demonstration data)
- `.env` (your local settings, optional — it is recreated if missing)

Do **not** copy `.venv` from a different computer with a different Python version; if you must, delete
`.venv` and reconnect to the internet once to rebuild it.

## 3. At the college

1. Plug in the pen drive and open the folder.
2. Double-click `offline\start.bat`.
3. The browser opens the login page. Sign in and run the demonstration.

If the browser does not open automatically, type `http://127.0.0.1:5000` in the address bar.

## 4. Demonstration walkthrough (about 6 minutes)

1. **Welcome animation** on first load.
2. **Login** with `admin01`. Show invalid credentials, then the correct ones.
3. **Dashboard** — KPIs, charts, runway occupancy, alerts. Click *Refresh*.
4. **Flight management** — add a flight, change its status, edit it, show the status rules.
5. **Arrivals / Departures** — the same record appears on both boards (shared database).
6. **Runway management** — try to allocate an occupied runway (conflict is rejected), then allocate a free one
   and release it.
7. **Radar** — simulation mode, sweep, select an aircraft, zoom, pause/reset.
8. **ATC instructions** — create a clearance, acknowledge it.
9. **Weather & NOTAM** — show the simulated observation and advisories.
10. **Alerts** — run a scan, resolve an alert.
11. **Reports** — choose *Daily airport activity*, preview, then **Download PDF**.
12. **Theme switch** and **User management** (role change), then logout.

## 5. Limitations of the offline version

| Cloud feature | Offline behaviour |
|---|---|
| Supabase Auth | Local accounts with scrypt password hashing (secure, but no email verification) |
| Email verification / recovery email | No mail service. The recovery link is written to the server log and to `instance\recovery_links.txt` |
| Multi-device synchronisation | Not available: data is stored in the local SQLite file |
| Supabase Realtime | Replaced by page refresh and 30-second dashboard polling |
| Weather API | Always simulated (`source = simulated`) |
| Cloud backup | Not available; copy `instance\oatms.db` to back up |

## 6. Troubleshooting

| Problem | Fix |
|---|---|
| "Python was not found" | Install Python 3.11+ from python.org and tick "Add Python to PATH" |
| Dependency install failed | Connect to the internet and run `start.bat` again |
| Port 5000 already in use | `set PORT=5050` is not used; run `.venv\Scripts\python.exe run.py --port 5050` |
| Blank page or stuck login | Clear `instance\oatms.db` to reseed the demo data, then restart |
| Forgot the demo password | Delete `instance\oatms.db`; the seed recreates the demo accounts |
| Antivirus blocks waitress | Allow the Python process, or use `run.py --port 5050` |
