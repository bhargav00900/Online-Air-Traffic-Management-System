# Supabase setup

1. Create a free project at <https://supabase.com/dashboard>.
2. Open **SQL Editor → New query**, paste the whole of `migrations/0001_init.sql` and run it.
   It creates 13 tables, indexes, checks, an `updated_at` trigger, role guards and Row Level Security policies.
3. **Project Settings → Database → Connection string → Session pooler (URI)**. Copy it and use it as
   `DATABASE_URL`, for example:

   ```
   postgresql://postgres.abcdwxyz:YOUR-DB-PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres
   ```

4. **Project Settings → API**:
   - Project URL → `SUPABASE_URL`
   - anon public key → `SUPABASE_ANON_KEY`
   - service_role key → `SUPABASE_SERVICE_KEY` (server side only; never in the browser)

5. **Authentication → URL Configuration**:
   - Site URL: `https://<your-render-app>.onrender.com`
   - Redirect URLs: `https://<your-render-app>.onrender.com/reset-password`,
     `https://<your-render-app>.onrender.com/**`

6. **Authentication → Providers → Email**: keep Email enabled. Email confirmation is recommended.

7. Set the application environment (`AUTH_MODE=supabase`, `COOKIE_SECURE=1`) and start the app once with
   `SEED_DEMO_DATA=1` to load the fictional dataset (`flask --app wsgi seed` if it was disabled).

8. Promote your own account to administrator after signing up:

   ```sql
   update profiles set role = 'admin' where username = 'your_username';
   ```

## Notes

- All timestamps are `timestamp without time zone` and hold UTC, matching the application.
- The Flask backend connects with the database password. RLS therefore protects direct Supabase API access
  and any future clients; the backend still enforces roles itself.
- Never expose `SUPABASE_SERVICE_KEY` in frontend code or commit it to GitHub.
