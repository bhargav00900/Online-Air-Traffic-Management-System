"""Verify Supabase PostgreSQL Row Level Security and role guards without mutating data.

Every check runs inside a transaction that is rolled back at the end, leaving
existing profiles, flights, and operational records completely untouched.

Usage:  .venv/Scripts/python.exe tests/verify_rls.py
"""

from __future__ import annotations

import json
import sys
import uuid
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Config  # noqa: E402
from app.db import Database  # noqa: E402

passed = 0
failed: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global passed
    if condition:
        passed += 1
        print(f"  PASS  {name}")
    else:
        failed.append(name)
        print(f"  FAIL  {name}  {detail}")


def _set_auth(conn, *, profile_id: str, email: str) -> None:
    raw_uuid = (
        f"{profile_id[:8]}-{profile_id[8:12]}-{profile_id[12:16]}-"
        f"{profile_id[16:20]}-{profile_id[20:32]}"
    )
    claims = json.dumps({"sub": raw_uuid, "email": email, "role": "authenticated"})
    conn.execute(text("SET LOCAL ROLE authenticated"))
    conn.execute(text("SELECT set_config('request.jwt.claims', :c, true)"), {"c": claims})


def _expect_blocked(conn, *, profile_id: str, email: str, sql: str, params: dict) -> bool:
    """Return True if an authenticated statement raises or affects 0 rows."""
    sp = conn.begin_nested()
    try:
        _set_auth(conn, profile_id=profile_id, email=email)
        result = conn.execute(text(sql), params)
        return result.rowcount == 0
    except SQLAlchemyError:
        return True
    finally:
        if sp.is_active:
            sp.rollback()


def main() -> int:
    url = Config.SQLALCHEMY_DATABASE_URI or ""
    if not url.startswith("postgresql"):
        print("SKIP: DATABASE_URL is not PostgreSQL; RLS check applies to Supabase Postgres.")
        return 0

    database = Database(url)
    ctrl_id = uuid.uuid4().hex
    adm_id = uuid.uuid4().hex
    dis_id = uuid.uuid4().hex
    ctrl_email = f"rlsctrl{ctrl_id[:8]}@gmail.com"
    adm_email = f"rlsadm{adm_id[:8]}@gmail.com"
    dis_email = f"rlsdis{dis_id[:8]}@gmail.com"

    print("OATMS - Live PostgreSQL RLS verification (rolled-back transaction)\n")
    try:
        with database.engine.connect() as conn:
            outer = conn.begin()
            try:
                # Seed ephemeral test rows inside the rolled-back transaction only.
                for pid, uname, mail, role, active in (
                    (ctrl_id, f"rlsctrl{ctrl_id[:6]}", ctrl_email, "controller", True),
                    (adm_id, f"rlsadm{adm_id[:6]}", adm_email, "admin", True),
                    (dis_id, f"rlsdis{dis_id[:6]}", dis_email, "controller", False),
                ):
                    conn.execute(
                        text(
                            "INSERT INTO public.profiles (id, username, email, full_name, role, auth_provider, is_active) "
                            "VALUES (:id, :u, :e, 'RLS Probe', :r, 'supabase', :a)"
                        ),
                        {"id": pid, "u": uname, "e": mail, "r": role, "a": active},
                    )

                check(
                    "Controller cannot self-elevate role to admin",
                    _expect_blocked(
                        conn,
                        profile_id=ctrl_id,
                        email=ctrl_email,
                        sql="UPDATE public.profiles SET role = 'admin' WHERE id = :id",
                        params={"id": ctrl_id},
                    ),
                )
                check(
                    "Controller cannot modify own is_active status",
                    _expect_blocked(
                        conn,
                        profile_id=ctrl_id,
                        email=ctrl_email,
                        sql="UPDATE public.profiles SET is_active = false WHERE id = :id",
                        params={"id": ctrl_id},
                    ),
                )
                check(
                    "Controller cannot modify protected email/auth_provider",
                    _expect_blocked(
                        conn,
                        profile_id=ctrl_id,
                        email=ctrl_email,
                        sql="UPDATE public.profiles SET email = 'other@gmail.com' WHERE id = :id",
                        params={"id": ctrl_id},
                    ),
                )

                with conn.begin_nested() as sp:
                    _set_auth(conn, profile_id=ctrl_id, email=ctrl_email)
                    res = conn.execute(
                        text("UPDATE public.profiles SET full_name = 'Updated Probe' WHERE id = :id"),
                        {"id": ctrl_id},
                    )
                    check("Active controller can update own full_name", res.rowcount == 1)
                    sp.rollback()

                check(
                    "Disabled user cannot self-reactivate",
                    _expect_blocked(
                        conn,
                        profile_id=dis_id,
                        email=dis_email,
                        sql="UPDATE public.profiles SET is_active = true WHERE id = :id",
                        params={"id": dis_id},
                    ),
                )
                check(
                    "Disabled user cannot edit own full_name",
                    _expect_blocked(
                        conn,
                        profile_id=dis_id,
                        email=dis_email,
                        sql="UPDATE public.profiles SET full_name = 'Sneaky' WHERE id = :id",
                        params={"id": dis_id},
                    ),
                )

                with conn.begin_nested() as sp:
                    _set_auth(conn, profile_id=dis_id, email=dis_email)
                    cnt = conn.execute(text("SELECT count(*) FROM public.flights")).scalar_one()
                    check("Disabled user reads 0 operational flight rows", cnt == 0, str(cnt))
                    sp.rollback()

                with conn.begin_nested() as sp:
                    _set_auth(conn, profile_id=ctrl_id, email=ctrl_email)
                    cnt = conn.execute(text("SELECT count(*) FROM public.airports")).scalar_one()
                    check("Active controller can read airports", cnt >= 1, str(cnt))
                    sp.rollback()

                check(
                    "Controller cannot insert profiles directly",
                    _expect_blocked(
                        conn,
                        profile_id=ctrl_id,
                        email=ctrl_email,
                        sql="INSERT INTO public.profiles (id, username, email, full_name, role) "
                            "VALUES (:id, 'hack99', 'hack99@gmail.com', 'Hack', 'admin')",
                        params={"id": uuid.uuid4().hex},
                    ),
                )

                check(
                    "Controller cannot delete flight rows",
                    _expect_blocked(
                        conn,
                        profile_id=ctrl_id,
                        email=ctrl_email,
                        sql="DELETE FROM public.flights",
                        params={},
                    ),
                )

                check(
                    "Authenticated admin cannot self-demote via PostgREST",
                    _expect_blocked(
                        conn,
                        profile_id=adm_id,
                        email=adm_email,
                        sql="UPDATE public.profiles SET role = 'controller' WHERE id = :id",
                        params={"id": adm_id},
                    ),
                )

                with conn.begin_nested() as sp:
                    _set_auth(conn, profile_id=adm_id, email=adm_email)
                    res = conn.execute(
                        text("UPDATE public.profiles SET role = 'admin' WHERE id = :id"),
                        {"id": ctrl_id},
                    )
                    check("Authenticated admin can promote another controller", res.rowcount == 1)
                    sp.rollback()

                # Verify SQL Editor / Flask backend (postgres) promotion and last-admin protection.
                with conn.begin_nested() as sp:
                    res = conn.execute(
                        text("UPDATE public.profiles SET role = 'admin' WHERE id = :id"),
                        {"id": ctrl_id},
                    )
                    check("Backend/SQL Editor can promote controller to admin", res.rowcount == 1)
                    sp.rollback()

                last_admin_blocked = False
                try:
                    with conn.begin_nested():
                        conn.execute(
                            text("UPDATE public.profiles SET role = 'controller' WHERE role = 'admin' AND is_active")
                        )
                except SQLAlchemyError:
                    last_admin_blocked = True
                check("Last active admin cannot be demoted in SQL", last_admin_blocked)

                pr_blocked = False
                try:
                    with conn.begin_nested():
                        _set_auth(conn, profile_id=adm_id, email=adm_email)
                        conn.execute(text("SELECT count(*) FROM public.password_resets")).scalar_one()
                except SQLAlchemyError:
                    pr_blocked = True
                check("Authenticated role denied access to password_resets", pr_blocked)
            finally:
                outer.rollback()
    finally:
        database.engine.dispose()

    print("\n" + "=" * 60)
    print(f"PASSED: {passed}   FAILED: {len(failed)}")
    if failed:
        for name in failed:
            print("  -", name)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
