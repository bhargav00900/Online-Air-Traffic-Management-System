"""Apply the SQL migration to the database in DATABASE_URL.

Run it from the project folder:

    .venv\\Scripts\\python.exe scripts/apply_schema.py

It reads supabase/migrations/*.sql in name order and runs every statement.
The migration is safe to run again: it creates objects only when they are absent
and it replaces the triggers, functions and policies.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sqlalchemy import text

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.config import Config  # noqa: E402
from app.db import Database  # noqa: E402

MIGRATIONS = ROOT / "supabase" / "migrations"


def split_statements(sql: str) -> list[str]:
    """Split a SQL script on semicolons, but not inside quotes, $$ blocks or comments."""
    statements: list[str] = []
    buffer: list[str] = []
    i = 0
    length = len(sql)
    dollar_tag = ""
    while i < length:
        char = sql[i]
        if dollar_tag:
            if sql.startswith(dollar_tag, i):
                buffer.append(dollar_tag)
                i += len(dollar_tag)
                dollar_tag = ""
                continue
            buffer.append(char)
            i += 1
            continue
        if char == "$":
            end = sql.find("$", i + 1)
            if end != -1:
                candidate = sql[i:end + 1]
                if candidate.strip("$").replace("_", "").isalnum() or candidate == "$$":
                    dollar_tag = candidate
                    buffer.append(candidate)
                    i = end + 1
                    continue
        if char in {"'", '"'}:
            buffer.append(char)
            i += 1
            while i < length:
                if sql[i] == char:
                    if i + 1 < length and sql[i + 1] == char:
                        buffer.append(char * 2)
                        i += 2
                        continue
                    buffer.append(char)
                    i += 1
                    break
                buffer.append(sql[i])
                i += 1
            continue
        if char == "-" and sql.startswith("--", i):
            end = sql.find("\n", i)
            i = length if end == -1 else end
            continue
        if char == "/" and sql.startswith("/*", i):
            end = sql.find("*/", i)
            i = length if end == -1 else end + 2
            continue
        if char == ";":
            statement = "".join(buffer).strip()
            if statement:
                statements.append(statement)
            buffer = []
            i += 1
            continue
        buffer.append(char)
        i += 1
    tail = "".join(buffer).strip()
    if tail:
        statements.append(tail)
    return statements


def main() -> int:
    url = Config.SQLALCHEMY_DATABASE_URI or ""
    if not url.startswith("postgresql"):
        print(f"FAIL: DATABASE_URL is not a Postgres URL ({url.split(':', 1)[0]}). Nothing applied.")
        return 1

    files = sorted(MIGRATIONS.glob("*.sql"))
    if not files:
        print(f"FAIL: no .sql files in {MIGRATIONS}")
        return 1

    database = Database(url)
    total = 0
    try:
        for path in files:
            statements = split_statements(path.read_text(encoding="utf-8"))
            print(f"{path.name}: {len(statements)} statements")
            for index, statement in enumerate(statements, start=1):
                try:
                    with database.engine.begin() as conn:
                        conn.execute(text(statement))
                except Exception as exc:  # noqa: BLE001
                    first = str(exc).splitlines()[0][:200]
                    head = " ".join(statement.split())[:80]
                    print(f"FAIL at statement {index}: {head}\n      {first}")
                    return 1
            total += len(statements)
    finally:
        database.engine.dispose()

    print(f"\nDone. {total} statements applied with no error.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
