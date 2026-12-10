"""A local stand-in for Supabase Auth and the PostgREST endpoint.

Test only. It speaks the same HTTP shapes as the real service so the Flask
backend can be exercised without a Supabase project or real keys.

It also mimics the SQL trigger `handle_new_auth_user()` from
supabase/migrations/0001_init.sql: when a user signs up it inserts a profiles
row into the very same SQLite database that the application uses. That is what
happens in production, and it is where the double profile creation shows up.
"""

from __future__ import annotations

import json
import socket
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

ANON_KEY = "stub-anon-key"
SERVICE_KEY = "stub-service-key"


def _utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


class SupabaseStub:
    def __init__(self, profiles_db: str | None = None):
        self.profiles_db = profiles_db
        self.users: dict[str, dict] = {}
        self.access_tokens: dict[str, str] = {}  # token -> email
        self.refresh_tokens: dict[str, str] = {}
        self.require_confirmation = False
        self.create_trigger_profile = True
        self.base_url = "http://127.0.0.1"
        self.sign_up_calls = 0
        self.sign_in_calls = 0
        self.refresh_calls = 0
        self.recoveries: list[dict] = []
        self.rest_profile_writes = 0
        self.requests: list[str] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._conn_lock = threading.Lock()
        self._connections: set[socket.socket] = set()

    # -- lifecycle ---------------------------------------------------------
    def start(self) -> str:
        stub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self):
                super().setup()
                with stub._conn_lock:
                    stub._connections.add(self.connection)

            def finish(self):
                try:
                    super().finish()
                finally:
                    with stub._conn_lock:
                        stub._connections.discard(self.connection)

            def log_message(self, *args):  # keep the test output clean
                pass

            # -- helpers --
            def _body(self) -> dict:
                length = int(self.headers.get("Content-Length") or 0)
                if not length:
                    return {}
                try:
                    return json.loads(self.rfile.read(length).decode("utf-8"))
                except ValueError:
                    return {}

            def _send(self, status: int, payload: dict | None = None) -> None:
                raw = json.dumps(payload or {}).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def _authorised(self) -> bool:
                return self.headers.get("apikey") in {ANON_KEY, SERVICE_KEY}

            # -- routing --
            def do_POST(self):  # noqa: N802 - http.server API
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                stub.requests.append(f"POST {parsed.path}")
                if not self._authorised():
                    return self._send(401, {"msg": "No API key found in request"})
                if parsed.path == "/auth/v1/signup":
                    return stub._sign_up(self, self._body())
                if parsed.path == "/auth/v1/token":
                    return stub._token(self, query, self._body())
                if parsed.path == "/auth/v1/recover":
                    return stub._recover(self, query, self._body())
                if parsed.path == "/rest/v1/profiles":
                    stub.rest_profile_writes += 1
                    return self._send(201, {})
                return self._send(404, {"msg": "Not found"})

            def do_PATCH(self):  # noqa: N802 - http.server API
                parsed = urlparse(self.path)
                stub.requests.append(f"PATCH {parsed.path}")
                if not self._authorised():
                    return self._send(401, {"msg": "No API key found in request"})
                if parsed.path == "/rest/v1/profiles":
                    stub.rest_profile_writes += 1
                    return self._send(204, {})
                return self._send(404, {"msg": "Not found"})

            def do_PUT(self):  # noqa: N802 - http.server API
                parsed = urlparse(self.path)
                stub.requests.append(f"PUT {parsed.path}")
                if not self._authorised():
                    return self._send(401, {"msg": "No API key found in request"})
                if parsed.path == "/auth/v1/user":
                    return stub._update_user(self, self._body())
                return self._send(404, {"msg": "Not found"})

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        self.base_url = f"http://127.0.0.1:{self._server.server_address[1]}"
        return self.base_url

    def stop(self) -> None:
        if self._server:
            with self._conn_lock:
                conns = list(self._connections)
            for sock in conns:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                try:
                    sock.close()
                except OSError:
                    pass
            self._server.shutdown()
            self._server.server_close()
            self._server = None

    # -- operations --------------------------------------------------------
    def _new_tokens(self, email: str) -> dict:
        access = uuid.uuid4().hex
        refresh_token = uuid.uuid4().hex
        self.access_tokens[access] = email
        self.refresh_tokens[refresh_token] = email
        return {"access_token": access, "refresh_token": refresh_token, "expires_in": 3600, "token_type": "bearer"}

    def _sign_up(self, handler, body: dict) -> None:
        self.sign_up_calls += 1
        email = str(body.get("email", "")).lower()
        password = str(body.get("password", ""))
        meta = body.get("data") or {}

        if email in self.users:
            if self.require_confirmation:
                # Real GoTrue hides existing accounts when confirmation is on.
                return handler._send(200, {"id": self.users[email]["id"], "email": email, "identities": []})
            return handler._send(
                422, {"code": 422, "error_code": "user_already_exists", "msg": "User already registered"}
            )

        user_id = str(uuid.uuid4())
        self.users[email] = {
            "id": user_id,
            "password": password,
            "confirmed": not self.require_confirmation,
            "meta": meta,
        }
        if self.create_trigger_profile:
            self._insert_trigger_profile(user_id, email, meta)

        if self.require_confirmation:
            return handler._send(
                200,
                {
                    "id": user_id,
                    "email": email,
                    "user_metadata": meta,
                    "identities": [{"id": user_id, "provider": "email"}],
                    "confirmation_sent_at": _utc(),
                },
            )
        payload = {"user": self._public_user(email), **self._new_tokens(email)}
        return handler._send(200, payload)

    def _token(self, handler, query: dict, body: dict) -> None:
        grant = (query.get("grant_type") or [""])[0]
        if grant == "password":
            self.sign_in_calls += 1
            email = str(body.get("email", "")).lower()
            user = self.users.get(email)
            if not user or user["password"] != body.get("password"):
                return handler._send(
                    400, {"error": "invalid_grant", "error_description": "Invalid login credentials"}
                )
            if not user["confirmed"]:
                return handler._send(400, {"code": 400, "error_code": "email_not_confirmed", "msg": "Email not confirmed"})
            return handler._send(200, {"user": self._public_user(email), **self._new_tokens(email)})

        if grant == "refresh_token":
            self.refresh_calls += 1
            email = self.refresh_tokens.pop(str(body.get("refresh_token", "")), "")
            if not email:
                return handler._send(400, {"error": "invalid_grant", "error_description": "Invalid Refresh Token"})
            return handler._send(200, {"user": self._public_user(email), **self._new_tokens(email)})

        return handler._send(400, {"msg": "Unsupported grant type"})

    def _recover(self, handler, query: dict, body: dict) -> None:
        self.recoveries.append(
            {"email": str(body.get("email", "")).lower(), "redirect_to": (query.get("redirect_to") or [""])[0]}
        )
        return handler._send(200, {})

    def _update_user(self, handler, body: dict) -> None:
        auth = self.headers_token(handler)
        email = self.access_tokens.get(auth)
        if not email:
            return handler._send(401, {"msg": "Invalid JWT"})
        password = str(body.get("password", ""))
        if len(password) < 6:
            return handler._send(422, {"code": 422, "error_code": "weak_password", "msg": "Password is too short"})
        self.users[email]["password"] = password
        return handler._send(200, self._public_user(email))

    def headers_token(self, handler) -> str:
        value = handler.headers.get("Authorization") or ""
        return value[7:] if value.lower().startswith("bearer ") else ""

    def _public_user(self, email: str) -> dict:
        user = self.users[email]
        return {
            "id": user["id"],
            "email": email,
            "email_confirmed_at": _utc() if user["confirmed"] else None,
            "user_metadata": user["meta"],
        }

    def _insert_trigger_profile(self, user_id: str, email: str, meta: dict) -> None:
        """Mirror of handle_new_auth_user() in the Supabase migration."""
        if not self.profiles_db:
            return
        profile_id = user_id.replace("-", "")
        username = (meta.get("username") or f"user{profile_id[:8]}")[:24]
        full_name = (meta.get("full_name") or "ATC Controller")[:120]
        now = _utc()
        connection = sqlite3.connect(self.profiles_db, timeout=15)
        try:
            connection.execute(
                """
                insert or ignore into profiles
                    (id, username, email, full_name, role, auth_provider, is_active, created_at, updated_at)
                values (?, ?, ?, ?, 'controller', 'supabase', 1, ?, ?)
                """,
                (profile_id, username, email, full_name, now, now),
            )
            connection.commit()
        finally:
            connection.close()
