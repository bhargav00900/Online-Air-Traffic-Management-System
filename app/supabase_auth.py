"""Supabase Auth REST client (server side only).

The browser never talks to Supabase. Flask is a small backend-for-frontend: it
holds the anon key (public by design), keeps the access and refresh tokens in a
signed, HttpOnly cookie and resolves usernames to emails on the server.

The service_role key is not needed: profile rows are created by the
`handle_new_auth_user()` trigger in supabase/migrations/0001_init.sql, and the
backend claims that row through its normal database connection.
"""

from __future__ import annotations

import requests

from .config import Config


class AuthError(Exception):
    def __init__(self, message: str, code: str = "auth_error"):
        super().__init__(message)
        self.message = message
        self.code = code


def is_configured() -> bool:
    return bool(Config.SUPABASE_URL and Config.SUPABASE_ANON_KEY)


# One pooled HTTPS connection: a new TLS handshake per sign-in added latency.
_session = requests.Session()


def _headers() -> dict:
    key = Config.SUPABASE_ANON_KEY
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _post(path: str, payload: dict, params: dict | None = None) -> dict:
    url = f"{Config.SUPABASE_URL}/auth/v1{path}"
    try:
        resp = _session.post(url, json=payload, params=params, headers=_headers(), timeout=15)
    except requests.RequestException as exc:
        raise AuthError("Authentication service is unreachable. Please try again.", "network") from exc
    data = _safe_json(resp)
    if resp.status_code >= 400:
        message, code = _classify(data, resp.status_code)
        raise AuthError(message, code)
    return data


def _safe_json(resp) -> dict:
    try:
        return resp.json()
    except ValueError:
        return {}


def _classify(data: dict, status: int) -> tuple[str, str]:
    """Map a Supabase error to a canonical (message, code) pair."""
    text = str(data.get("msg") or data.get("error_description") or data.get("message") or "").lower()
    code = str(data.get("error_code") or "").lower()
    if "already registered" in text or "already been registered" in text or code == "user_already_exists":
        return (
            "An account may already exist with this email. Try signing in or recovering your account.",
            "user_already_exists",
        )
    if "email not confirmed" in text or code == "email_not_confirmed" or "not confirmed" in text:
        return ("Please confirm your email address before signing in.", "email_not_confirmed")
    if "rate limit" in text or status == 429 or "rate_limit" in code:
        return ("Too many attempts. Please wait a moment and try again.", "rate_limit")
    if (
        "invalid login" in text
        or "invalid_grant" in text
        or "invalid credentials" in text
        or code in {"invalid_credentials", "invalid_grant"}
    ):
        return ("Incorrect username/email or password.", "invalid_credentials")
    if "password" in text and ("least" in text or "weak" in text or code == "weak_password"):
        return ("Password must contain at least 8 characters.", "weak_password")
    if status == 400:
        return ("Incorrect username/email or password.", "invalid_credentials")
    return ("Sign-in failed. Please check your details and try again.", f"http_{status}")


def sign_up(email: str, password: str, metadata: dict) -> dict:
    return _post("/signup", {"email": email, "password": password, "data": metadata})


def sign_in(email: str, password: str) -> dict:
    return _post("/token", {"email": email, "password": password}, params={"grant_type": "password"})


def refresh(refresh_token: str) -> dict:
    return _post("/token", {"refresh_token": refresh_token}, params={"grant_type": "refresh_token"})


def send_recovery(email: str, redirect_to: str) -> None:
    _post("/recover", {"email": email}, params={"redirect_to": redirect_to})


def update_password(access_token: str, password: str) -> None:
    url = f"{Config.SUPABASE_URL}/auth/v1/user"
    headers = {
        "apikey": Config.SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/json",
    }
    try:
        resp = _session.put(url, json={"password": password}, headers=headers, timeout=15)
    except requests.RequestException as exc:
        raise AuthError("Could not reach the authentication service.", "network") from exc
    if resp.status_code >= 400:
        raise AuthError("The recovery link is invalid or has expired. Request a new one.", "invalid_token")



