"""Supabase Auth REST client (server side only).

The browser never talks to Supabase. Flask is a small backend-for-frontend:
it holds the anon key (public by design) and the service key (server side only,
never sent to the browser) and keeps tokens in a signed, HttpOnly cookie.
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


def _headers(service: bool = False) -> dict:
    key = Config.SUPABASE_SERVICE_KEY if service else Config.SUPABASE_ANON_KEY
    if service and not key:
        raise AuthError("Supabase service key is not configured.", "config_error")
    return {"apikey": key, "Authorization": f"Bearer {key}", "Content-Type": "application/json"}


def _post(path: str, payload: dict, params: dict | None = None, service: bool = False) -> dict:
    url = f"{Config.SUPABASE_URL}/auth/v1{path}"
    try:
        resp = requests.post(url, json=payload, params=params, headers=_headers(service), timeout=15)
    except requests.RequestException as exc:
        raise AuthError("Authentication service is unreachable. Please try again.", "network") from exc
    data = _safe_json(resp)
    if resp.status_code >= 400:
        raise AuthError(_message(data, resp.status_code), _code(data, resp.status_code))
    return data


def _safe_json(resp) -> dict:
    try:
        return resp.json()
    except ValueError:
        return {}


def _message(data: dict, status: int) -> str:
    text = str(data.get("msg") or data.get("error_description") or data.get("message") or "").lower()
    if "already registered" in text or "already been registered" in text:
        return "An account may already exist with this email. Try signing in or recovering your account."
    if "invalid login" in text or "invalid_grant" in text or status == 400:
        return "Incorrect username/email or password."
    if "email not confirmed" in text:
        return "Please confirm your email address before signing in."
    if "rate limit" in text or status == 429:
        return "Too many attempts. Please wait a moment and try again."
    if "password" in text and "least" in text:
        return "Password must contain at least 8 characters."
    return "Sign-in failed. Please check your details and try again."


def _code(data: dict, status: int) -> str:
    text = str(data.get("msg") or data.get("error_code") or data.get("error") or "").lower()
    return text.replace(" ", "_")[:60] or f"http_{status}"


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
        resp = requests.put(url, json={"password": password}, headers=headers, timeout=15)
    except requests.RequestException as exc:
        raise AuthError("Could not reach the authentication service.", "network") from exc
    if resp.status_code >= 400:
        raise AuthError("The recovery link is invalid or has expired. Request a new one.", "invalid_token")


def admin_create_profile_row(payload: dict) -> None:
    """Insert the profiles row after signup using the service key (backend only)."""
    if not Config.SUPABASE_SERVICE_KEY:
        return
    url = f"{Config.SUPABASE_URL}/rest/v1/profiles"
    headers = {**_headers(service=True), "Prefer": "resolution=merge-duplicates,return=minimal"}
    try:
        requests.post(url, json=payload, headers=headers, params={"on_conflict": "id"}, timeout=15)
    except requests.RequestException:
        # The profile is created on first successful sign-in as a fallback.
        pass
