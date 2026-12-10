# Supabase setup

1. Create a free project at <https://supabase.com/dashboard>.
2. Run `.venv\Scripts\python.exe scripts/apply_schema.py` locally, or open
   **SQL Editor → New query** and run `migrations/0001_init.sql`,
   `migrations/0002_performance_indexes.sql` and `migrations/0003_harden_profiles_rls.sql` in order.
   It creates 13 tables, indexes, checks, an `updated_at` trigger, role/status guards and hardened Row Level Security policies.
3. **Project Settings → Database → Connection string → Session pooler (URI)**. Copy it and use it as
   `DATABASE_URL`, for example:

   ```
   postgresql://postgres.abcdwxyz:YOUR-DB-PASSWORD@aws-0-ap-south-1.pooler.supabase.com:5432/postgres
   ```

4. **Project Settings → API**:
   - Project URL → `SUPABASE_URL`
   - anon public key → `SUPABASE_ANON_KEY`
   - the service_role key is not needed: the `handle_new_auth_user()` trigger in the SQL file creates the
     profile row for each new auth user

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
- Never commit keys or the database password to GitHub.
- Profile rows have one owner: the `on_auth_user_created` trigger. The backend claims that row and never
  inserts a second one, so a sign-up cannot fail with a duplicate username or email.
- This path is covered by `tests/supabase_mode_test.py`, which runs the app with `AUTH_MODE=supabase`
  against a local stand-in for the Supabase Auth API.
