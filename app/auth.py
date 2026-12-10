"""Authentication, sessions and role-based access control."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import current_app, g, jsonify, redirect, request, session, url_for
from werkzeug.security import check_password_hash, generate_password_hash

from . import supabase_auth
from .db import session_scope
from .models import ROLES, PasswordReset, Profile, UserPreference, utcnow
from .rate_limit import hit
from .utils import initials
from .validators import normalise_email, normalise_username

REMEMBER_DAYS = 30
LOCAL_SESSION_HOURS = 8


class AuthProblem(Exception):
    def __init__(self, message: str, field: str | None = None, status: int = 400):
        super().__init__(message)
        self.message = message
        self.field = field
        self.status = status


# --------------------------------------------------------------------------
# Password helpers (local mode only)
# --------------------------------------------------------------------------
def hash_password(password: str) -> str:
    return generate_password_hash(password, method="scrypt")


def verify_password(password_hash: str | None, password: str) -> bool:
    if not password_hash:
        return False
    try:
        return check_password_hash(password_hash, password)
    except ValueError:
        return False


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------
# Session handling
# --------------------------------------------------------------------------
def _start_session(profile: Profile, remember: bool) -> None:
    session.clear()
    session.permanent = True
    session["uid"] = profile.id
    session["role"] = profile.role
    session["username"] = profile.username
    session["remember"] = bool(remember)
    session["issued_at"] = int(utcnow().timestamp())
    if remember:
        current_app.permanent_session_lifetime = timedelta(days=REMEMBER_DAYS)
    else:
        current_app.permanent_session_lifetime = timedelta(hours=LOCAL_SESSION_HOURS)
    session["csrf"] = secrets.token_urlsafe(32)


def end_session() -> None:
    session.clear()


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def current_user() -> Profile | None:
    if "user" in g:
        return g.user
    uid = session.get("uid")
    g.user = None
    if uid:
        with session_scope() as db:
            profile = db.get(Profile, uid)
            if profile and profile.is_active:
                g.user = profile
            else:
                session.clear()
    return g.user


def current_preferences() -> UserPreference | None:
    user = current_user()
    if not user:
        return None
    with session_scope() as db:
        prefs = db.get(UserPreference, user.id)
        if prefs:
            return prefs
        prefs = UserPreference(user_id=user.id, theme="dark", time_format="24h")
        db.add(prefs)
        return prefs


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Your session has ended. Please sign in again.", "auth": True}), 401
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapper


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Your session has ended. Please sign in again.", "auth": True}), 401
            return redirect(url_for("auth.login", next=request.path))
        if user.role != "admin":
            if request.path.startswith("/api/"):
                return jsonify({"ok": False, "error": "Administrator permission is required for this action."}), 403
            return redirect(url_for("dashboard.index", denied=1))
        return view(*args, **kwargs)

    return wrapper


def write_forbidden(view):
    """Controllers may read everything; only admins may delete records."""

    @wraps(view)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user:
            return jsonify({"ok": False, "error": "Your session has ended. Please sign in again.", "auth": True}), 401
        if user.role != "admin":
            return jsonify({"ok": False, "error": "Only an administrator can perform this action."}), 403
        return view(*args, **kwargs)

    return wrapper


# --------------------------------------------------------------------------
# Registration / login / recovery
# --------------------------------------------------------------------------
def ensure_username_free(db, username: str) -> None:
    exists = db.query(Profile).filter(Profile.username == username).first()
    if exists:
        raise AuthProblem("This username is already taken.", "username", 409)


def ensure_email_free(db, email: str) -> None:
    exists = db.query(Profile).filter(Profile.email == email).first()
    if exists:
        raise AuthProblem(
            "An account may already exist with this email. Try signing in or recovering your account.",
            "email",
            409,
        )


def register_user(*, full_name: str, username: str, email: str, password: str, ip: str) -> dict:
    """Create an account. New accounts always receive the restricted role."""
    allowed, retry = hit(f"register:{ip}", 10, 3600)
    if not allowed:
        raise AuthProblem(f"Too many sign-up attempts. Please try again in {retry} seconds.", None, 429)

    username = normalise_username(username)
    email = normalise_email(email)
    full_name = (full_name or "").strip()

    with session_scope() as db:
        ensure_username_free(db, username)
        ensure_email_free(db, email)

        if current_app.config["AUTH_MODE"] == "supabase" and supabase_auth.is_configured():
            try:
                result = supabase_auth.sign_up(
                    email,
                    password,
                    {"username": username, "full_name": full_name, "role": "controller"},
                )
            except supabase_auth.AuthError as exc:
                field = "email" if "already" in exc.message.lower() else None
                raise AuthProblem(exc.message, field, 400) from exc

            supa_user = result.get("user") or result
            supa_id = (supa_user.get("id") or "").replace("-", "")[:32]
            payload = {
                "username": username,
                "email": email,
                "full_name": full_name,
                "role": "controller",
                "auth_provider": "supabase",
            }
            if supa_id:
                payload["id"] = supa_id
            profile = Profile(**payload)
            db.add(profile)
            db.flush()
            db.add(UserPreference(user_id=profile.id, theme="dark"))
            supabase_auth.admin_create_profile_row(
                {
                    "id": profile.id,
                    "username": username,
                    "email": email,
                    "full_name": full_name,
                    "role": "controller",
                }
            )
            return {
                "pending_confirmation": not bool(result.get("access_token")),
                "profile_id": profile.id,
                "message": "Account created. Check your Gmail inbox to confirm the address.",
            }

        profile = Profile(
            username=username,
            email=email,
            full_name=full_name,
            role="controller",
            auth_provider="local",
            password_hash=hash_password(password),
        )
        db.add(profile)
        db.flush()
        db.add(UserPreference(user_id=profile.id, theme="dark"))
        return {"pending_confirmation": False, "profile_id": profile.id, "message": "Account created."}


def authenticate(identifier: str, password: str, ip: str, remember: bool = False) -> Profile:
    """Validate credentials and start a session."""
    allowed, retry = hit(f"login:{ip}", 8, 300)
    if not allowed:
        raise AuthProblem(
            f"Too many failed sign-in attempts. Please wait {retry} seconds before trying again.",
            None,
            429,
        )

    identifier = (identifier or "").strip()
    with session_scope() as db:
        profile = None
        if identifier:
            profile = (
                db.query(Profile)
                .filter(Profile.username == normalise_username(identifier))
                .first()
            )
            if not profile and "@" in identifier:
                profile = db.query(Profile).filter(Profile.email == normalise_email(identifier)).first()

        mode = current_app.config["AUTH_MODE"]
        if mode == "supabase" and supabase_auth.is_configured():
            if not profile:
                raise AuthProblem("Incorrect username/email or password.", None, 401)
            try:
                result = supabase_auth.sign_in(profile.email, password)
            except supabase_auth.AuthError as exc:
                hint = " Don't have an account? Create a new account first."
                raise AuthProblem(exc.message + hint, None, 401) from exc
            session["access_token"] = result.get("access_token")
            session["refresh_token"] = result.get("refresh_token")
            session["token_exp"] = int(utcnow().timestamp()) + int(result.get("expires_in") or 3600)
        else:
            if not profile or not verify_password(profile.password_hash, password):
                hint = " Don't have an account? Create a new account first."
                raise AuthProblem("Incorrect username/email or password." + hint, None, 401)
            if not profile.is_active:
                raise AuthProblem("This account is disabled. Contact an administrator.", None, 403)

        profile.last_login_at = utcnow()
        profile.updated_at = utcnow()
        _start_session(profile, remember)
        return profile


def refresh_supabase_session() -> None:
    """Refresh the Supabase access token when it is close to expiry."""
    if current_app.config["AUTH_MODE"] != "supabase":
        return
    refresh_token = session.get("refresh_token")
    if not refresh_token:
        return
    if int(session.get("token_exp") or 0) > int(utcnow().timestamp()) + 60:
        return
    try:
        result = supabase_auth.refresh(refresh_token)
    except (supabase_auth.AuthError, Exception):  # noqa: BLE001 - never break a request here
        session.clear()
        return
    session["access_token"] = result.get("access_token")
    session["refresh_token"] = result.get("refresh_token")
    session["token_exp"] = int(utcnow().timestamp()) + int(result.get("expires_in") or 3600)


def request_password_reset(email: str, base_url: str, ip: str) -> dict:
    """Always answers generically so account existence is not revealed."""
    allowed, retry = hit(f"recover:{ip}", 5, 900)
    if not allowed:
        raise AuthProblem(f"Too many recovery requests. Please wait {retry} seconds.", None, 429)

    generic = "If an account exists for that Gmail address, a recovery link has been sent."
    email = normalise_email(email)

    if current_app.config["AUTH_MODE"] == "supabase" and supabase_auth.is_configured():
        try:
            supabase_auth.send_recovery(email, f"{base_url}/reset-password")
        except (supabase_auth.AuthError, Exception):  # noqa: BLE001
            pass
        return {"message": generic}

    with session_scope() as db:
        profile = db.query(Profile).filter(Profile.email == email).first()
        if not profile:
            return {"message": generic}
        token = secrets.token_urlsafe(32)
        db.add(
            PasswordReset(
                user_id=profile.id,
                token_hash=hash_token(token),
                expires_at=utcnow() + timedelta(hours=1),
            )
        )
        db.flush()
        link = f"{base_url}/reset-password?token={token}"
        current_app.logger.info("Offline password recovery link for %s: %s", profile.username, link)
        try:
            with open(f"{current_app.instance_path}/recovery_links.txt", "a", encoding="utf-8") as handle:
                handle.write(f"{utcnow().isoformat()}Z  {profile.username}  {link}\n")
        except OSError:
            pass
    return {
        "message": generic,
        "demo_note": "Local demo mode: the recovery link is written to the server log and to instance/recovery_links.txt.",
    }


def apply_local_reset(token: str, password: str) -> None:
    with session_scope() as db:
        record = db.query(PasswordReset).filter(PasswordReset.token_hash == hash_token(token)).first()
        if not record or record.used_at or record.expires_at < utcnow():
            raise AuthProblem("The recovery link is invalid or has expired. Request a new one.", None, 400)
        profile = db.get(Profile, record.user_id)
        if not profile:
            raise AuthProblem("The recovery link is invalid or has expired.", None, 400)
        profile.password_hash = hash_password(password)
        profile.updated_at = utcnow()
        record.used_at = utcnow()


def profile_public(profile: Profile) -> dict:
    return {
        "id": profile.id,
        "username": profile.username,
        "email": profile.email,
        "full_name": profile.full_name,
        "role": profile.role,
        "role_label": "Administrator" if profile.role == "admin" else "ATC Controller",
        "initials": initials(profile.full_name),
        "created_at": profile.created_at.isoformat() if profile.created_at else None,
        "last_login_at": profile.last_login_at.isoformat() if profile.last_login_at else None,
        "role_valid": profile.role in ROLES,
    }
