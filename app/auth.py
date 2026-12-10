"""Authentication, sessions and role-based access control."""

from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from functools import wraps

from flask import current_app, g, jsonify, redirect, request, session, url_for
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from werkzeug.security import check_password_hash, generate_password_hash

from . import supabase_auth
from .db import read_session, session_scope
from .models import ROLES, Alert, PasswordReset, Profile, UserPreference, utcnow
from .rate_limit import clear as clear_attempts
from .rate_limit import hit
from .utils import initials
from .validators import normalise_email, normalise_username

REMEMBER_DAYS = 30
LOCAL_SESSION_HOURS = 8
INVALID_LOGIN_MESSAGE = (
    "Incorrect username/email or password. Don't have an account? Create a new account first."
)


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
    ttl = timedelta(days=REMEMBER_DAYS) if remember else timedelta(hours=LOCAL_SESSION_HOURS)
    now = utcnow()
    session["uid"] = profile.id
    session["role"] = profile.role
    session["username"] = profile.username
    session["remember"] = bool(remember)
    session["issued_at"] = int(now.timestamp())
    session["expires_at"] = int((now + ttl).timestamp())
    session["csrf"] = secrets.token_urlsafe(32)
    # The signed-in user changed, so the cached layout state is stale.
    g._shell_state = (profile, None, 0)
    g.user = profile


def end_session() -> None:
    session.clear()


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def shell_state() -> tuple[Profile | None, UserPreference | None, int]:
    """Load the signed-in profile, its preferences and the unread alert count.

    The page layout needs all three on every request. They are fetched in one
    query and cached for the rest of the request, because each Supabase round
    trip costs about 150 ms.
    """
    if "_shell_state" in g:
        return g._shell_state

    result: tuple[Profile | None, UserPreference | None, int] = (None, None, 0)
    uid = session.get("uid")
    expires_at = session.get("expires_at")
    if uid and expires_at is not None and int(utcnow().timestamp()) > int(expires_at):
        session.clear()
        uid = None
    if uid:
        unread = (
            select(func.count(Alert.id))
            .where(Alert.is_read.is_(False), Alert.status == "open")
            .scalar_subquery()
        )
        with read_session() as db:
            row = (
                db.query(Profile, UserPreference, unread)
                .outerjoin(UserPreference, UserPreference.user_id == Profile.id)
                .filter(Profile.id == uid)
                .first()
            )
        if row and row[0] is not None and row[0].is_active:
            prefs = row[1]
            if prefs is None:
                # One-time repair for an account without a preferences row.
                with session_scope() as db:
                    prefs = UserPreference(user_id=row[0].id, theme="dark", time_format="24h")
                    db.add(prefs)
            result = (row[0], prefs, int(row[2] or 0))
        else:
            session.clear()

    g._shell_state = result
    g.user = result[0]
    return result


def current_user() -> Profile | None:
    if "user" in g:
        return g.user
    return shell_state()[0]


def current_preferences() -> UserPreference | None:
    if not current_user():
        return None
    return shell_state()[1]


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


def _supabase_profile(db, supa_id: str, *, username: str, email: str, full_name: str) -> Profile:
    """Reuse the profile row that the Supabase trigger already created.

    `handle_new_auth_user()` in supabase/migrations/0001_init.sql inserts a
    profiles row for every new auth user. The backend must therefore claim that
    row instead of inserting a second one. The insert below is only a fallback
    for a project that did not install the trigger.
    """
    profile = db.get(Profile, supa_id) if supa_id else None
    if profile is None:
        profile = db.query(Profile).filter(Profile.email == email).first()

    if profile is None:
        values = {
            "username": username,
            "email": email,
            "full_name": full_name,
            "role": "controller",
            "auth_provider": "supabase",
        }
        if supa_id:
            values["id"] = supa_id
        profile = Profile(**values)
        db.add(profile)
    else:
        profile.username = username
        profile.email = email
        profile.full_name = full_name
        profile.auth_provider = "supabase"
        profile.updated_at = utcnow()

    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AuthProblem(
            "This username or Gmail address was just taken. Please choose another.", "username", 409
        ) from exc

    if db.get(UserPreference, profile.id) is None:
        db.add(UserPreference(user_id=profile.id, theme="dark"))
    return profile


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
            identities = supa_user.get("identities")
            # Supabase hides existing accounts when email confirmation is on and
            # answers 200 with an empty identity list. No auth user was created,
            # so creating a profile here would lock the address out for good.
            if not supa_user.get("id") or identities == []:
                raise AuthProblem(
                    "An account may already exist with this email. Try signing in or recovering your account.",
                    "email",
                    409,
                )
            supa_id = str(supa_user["id"]).replace("-", "")[:32]
            profile = _supabase_profile(
                db, supa_id, username=username, email=email, full_name=full_name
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
            # One query for both the username and the email form.
            username = normalise_username(identifier)
            email = normalise_email(identifier) if "@" in identifier else username
            profile = (
                db.query(Profile)
                .filter(or_(Profile.username == username, Profile.email == email))
                .order_by(Profile.username == username)
                .first()
            )

        mode = current_app.config["AUTH_MODE"]
        tokens = None
        if mode == "supabase" and supabase_auth.is_configured():
            if not profile:
                raise AuthProblem(INVALID_LOGIN_MESSAGE, None, 401)
            if not profile.is_active:
                raise AuthProblem("This account is disabled. Contact an administrator.", None, 403)
            try:
                result = supabase_auth.sign_in(profile.email, password)
            except supabase_auth.AuthError as exc:
                if exc.code == "invalid_credentials":
                    raise AuthProblem(INVALID_LOGIN_MESSAGE, None, 401) from exc
                status = 429 if exc.code == "rate_limit" else 401
                raise AuthProblem(exc.message, None, status) from exc
            tokens = result
            supa_id = str((result.get("user") or {}).get("id") or "").replace("-", "")[:32]
            if supa_id and supa_id != profile.id:
                # The auth account was replaced (for example by a manual fix in
                # the Supabase dashboard). Follow the linked profile instead.
                linked = db.get(Profile, supa_id)
                if linked is None or not linked.is_active:
                    current_app.logger.error(
                        "Supabase user %s has no active profile row; check the signup trigger.", supa_id
                    )
                    raise AuthProblem(
                        "This account is not linked to a profile. Contact an administrator.", None, 403
                    )
                profile = linked
        else:
            if not profile or not verify_password(profile.password_hash, password):
                raise AuthProblem(INVALID_LOGIN_MESSAGE, None, 401)
            if not profile.is_active:
                raise AuthProblem("This account is disabled. Contact an administrator.", None, 403)

        # A successful sign-in must not count towards the lockout budget, or a
        # shared office IP locks itself out after a few normal sign-ins.
        clear_attempts(f"login:{ip}")
        profile.last_login_at = utcnow()
        profile.updated_at = utcnow()
        # Must run before the tokens are stored: _start_session clears the session.
        _start_session(profile, remember)
        if tokens:
            session["access_token"] = tokens.get("access_token")
            session["refresh_token"] = tokens.get("refresh_token")
            session["token_exp"] = int(utcnow().timestamp()) + int(tokens.get("expires_in") or 3600)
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
