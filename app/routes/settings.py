"""User profile and preferences."""

from flask import Blueprint, current_app, jsonify, render_template, request, session

from .. import supabase_auth
from ..auth import current_preferences, current_user, hash_password, login_required, verify_password
from ..db import read_session, session_scope
from ..models import Profile, UserPreference, utcnow
from ..services.activity import log_activity
from ..validators import (
    normalise_username,
    validate_password,
    validate_username,
)

bp = Blueprint("settings", __name__)


@bp.get("/settings")
@login_required
def index():
    user = current_user()
    prefs = current_preferences()
    with read_session() as db:
        profile = db.get(Profile, user.id)
        theme = prefs.theme if prefs else "dark"
        time_format = prefs.time_format if prefs else "24h"
        timezone_label = prefs.timezone_label if prefs else "UTC"
    return render_template(
        "pages/settings.html",
        profile=profile,
        prefs_theme=theme,
        prefs_time_format=time_format,
        prefs_timezone=timezone_label,
        auth_mode=current_app.config["AUTH_MODE"],
    )


@bp.patch("/api/profile")
@login_required
def api_profile():
    payload = request.get_json(silent=True) or {}
    user = current_user()
    full_name = str(payload.get("full_name", user.full_name)).strip()[:120]
    username = str(payload.get("username", user.username)).strip()

    if len(full_name) < 3:
        return jsonify({"ok": False, "error": "Enter your full name.", "field": "full_name"}), 422
    problem = validate_username(username)
    if problem:
        return jsonify({"ok": False, "error": problem, "field": "username"}), 422

    with session_scope() as db:
        clash = (
            db.query(Profile)
            .filter(Profile.username == normalise_username(username), Profile.id != user.id)
            .first()
        )
        if clash:
            return jsonify({"ok": False, "error": "This username is already taken.", "field": "username"}), 409
        profile = db.get(Profile, user.id)
        profile.full_name = full_name
        profile.username = normalise_username(username)
        profile.updated_at = utcnow()
        session["username"] = profile.username
        log_activity(db, user, "profile.update", "profile", profile.id, "Profile details updated.")
    return jsonify({"ok": True, "message": "Profile updated."})


@bp.post("/api/profile/password")
@login_required
def api_password():
    payload = request.get_json(silent=True) or {}
    user = current_user()
    current_password = str(payload.get("current_password", ""))
    new_password = str(payload.get("new_password", ""))
    confirm = str(payload.get("confirm_password", ""))

    if not current_password:
        return jsonify({"ok": False, "error": "Enter your current password.", "field": "current_password"}), 422
    problem = validate_password(new_password)
    if problem:
        return jsonify({"ok": False, "error": problem, "field": "new_password"}), 422
    if new_password != confirm:
        return jsonify({"ok": False, "error": "Passwords do not match.", "field": "confirm_password"}), 422
    if new_password == current_password:
        return jsonify({"ok": False, "error": "Choose a different password.", "field": "new_password"}), 422

    if current_app.config["AUTH_MODE"] == "supabase" and supabase_auth.is_configured():
        try:
            result = supabase_auth.sign_in(user.email, current_password)
            supabase_auth.update_password(result.get("access_token", ""), new_password)
        except supabase_auth.AuthError as exc:
            return jsonify({"ok": False, "error": exc.message, "field": "current_password"}), 400
        if result.get("access_token"):
            session["access_token"] = result.get("access_token")
            session["refresh_token"] = result.get("refresh_token")
            session["token_exp"] = int(utcnow().timestamp()) + int(result.get("expires_in") or 3600)
        with session_scope() as db:
            log_activity(db, user, "profile.password", "profile", user.id, "Password changed.")
    else:
        with session_scope() as db:
            profile = db.get(Profile, user.id)
            if not verify_password(profile.password_hash, current_password):
                return jsonify({"ok": False, "error": "Current password is incorrect.", "field": "current_password"}), 422
            profile.password_hash = hash_password(new_password)
            profile.updated_at = utcnow()
            log_activity(db, user, "profile.password", "profile", profile.id, "Password changed.")
    return jsonify({"ok": True, "message": "Password updated."})


@bp.patch("/api/prefs/theme")
@login_required
def api_theme():
    payload = request.get_json(silent=True) or {}
    theme = str(payload.get("theme", "dark"))
    if theme not in {"dark", "light"}:
        return jsonify({"ok": False, "error": "Select a valid theme."}), 422
    user = current_user()
    with session_scope() as db:
        prefs = db.get(UserPreference, user.id)
        if not prefs:
            prefs = UserPreference(user_id=user.id)
            db.add(prefs)
        prefs.theme = theme
        prefs.updated_at = utcnow()
    return jsonify({"ok": True, "message": "Theme preference saved."})


@bp.patch("/api/prefs")
@login_required
def api_prefs():
    payload = request.get_json(silent=True) or {}
    user = current_user()
    with session_scope() as db:
        prefs = db.get(UserPreference, user.id)
        if prefs is None:
            prefs = UserPreference(user_id=user.id)
            db.add(prefs)
        if "theme" in payload:
            if payload["theme"] not in {"dark", "light"}:
                return jsonify({"ok": False, "error": "Select a valid theme.", "field": "theme"}), 422
            prefs.theme = payload["theme"]
        if "time_format" in payload:
            if payload["time_format"] not in {"24h", "12h"}:
                return jsonify({"ok": False, "error": "Select a valid time format.", "field": "time_format"}), 422
            prefs.time_format = payload["time_format"]
        prefs.updated_at = utcnow()
    return jsonify({"ok": True, "message": "Preferences saved."})
