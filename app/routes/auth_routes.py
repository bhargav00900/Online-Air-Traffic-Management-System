"""Authentication pages and API endpoints."""

import secrets

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from ..auth import (
    AuthProblem,
    apply_local_reset,
    authenticate,
    current_user,
    end_session,
    register_user,
    request_password_reset,
)
from ..db import read_session, session_scope
from ..models import Profile
from ..utils import client_ip
from ..validators import (
    normalise_email,
    normalise_username,
    validate_email,
    validate_password,
    validate_username,
)

bp = Blueprint("auth", __name__)


def _safe_next(value: str | None) -> str:
    if value and value.startswith("/") and not value.startswith("//"):
        return value
    return url_for("dashboard.index")


def _json_error(message: str, field: str | None = None, status: int = 400):
    return jsonify({"ok": False, "error": message, "field": field}), status


@bp.get("/login")
def login():
    if current_user():
        return redirect(url_for("dashboard.index"))
    return render_template(
        "auth/login.html",
        next_url=request.args.get("next", ""),
        message=request.args.get("message"),
        mode=current_app.config["AUTH_MODE"],
    )


@bp.post("/login")
def login_form():
    """No-JavaScript fallback for the login form."""
    token = request.form.get("csrf_token", "")
    if not token or not secrets.compare_digest(token, session.get("csrf", "")):
        flash("Your security token expired. Reload the page.", "error")
        return redirect(url_for("auth.login"))
    identifier = request.form.get("identifier", "")
    password = request.form.get("password", "")
    remember = request.form.get("remember") == "on"
    try:
        authenticate(identifier, password, client_ip(), remember)
    except AuthProblem as problem:
        flash(problem.message, "error")
        return redirect(url_for("auth.login"))
    return redirect(_safe_next(request.form.get("next")))


@bp.get("/register")
def register():
    if current_user():
        return redirect(url_for("dashboard.index"))
    return render_template("auth/register.html")


@bp.get("/forgot-password")
def forgot():
    if current_user():
        return redirect(url_for("dashboard.index"))
    return render_template("auth/forgot.html")


@bp.get("/reset-password")
def reset():
    return render_template("auth/reset.html", token=request.args.get("token", ""))


@bp.post("/logout")
def logout():
    """Form-based logout (works without JavaScript)."""
    token = request.form.get("csrf_token", "")
    if token and secrets.compare_digest(token, session.get("csrf", "")):
        end_session()
        return redirect(url_for("auth.login", message="You have been signed out."))
    return redirect(url_for("dashboard.index"))


# ---------------------------------------------------------------------------
# JSON API
# ---------------------------------------------------------------------------
@bp.post("/api/auth/login")
def api_login():
    payload = request.get_json(silent=True) or {}
    identifier = str(payload.get("identifier", "")).strip()
    password = str(payload.get("password", ""))
    remember = bool(payload.get("remember"))

    if not identifier:
        return _json_error("Enter your username or Gmail address.", "identifier")
    if not password:
        return _json_error("Enter your password.", "password")

    try:
        profile = authenticate(identifier, password, client_ip(), remember)
    except AuthProblem as problem:
        return _json_error(problem.message, problem.field, problem.status)

    return jsonify(
        {
            "ok": True,
            "message": f"Signed in as {profile.full_name}.",
            "redirect": _safe_next(payload.get("next")),
            "user": {"username": profile.username, "role": profile.role},
        }
    )


@bp.post("/api/auth/register")
def api_register():
    payload = request.get_json(silent=True) or {}
    full_name = str(payload.get("full_name", "")).strip()
    username = str(payload.get("username", "")).strip()
    email = str(payload.get("email", "")).strip()
    password = str(payload.get("password", ""))
    confirm = str(payload.get("confirm_password", ""))

    if len(full_name) < 3:
        return _json_error("Enter your full name (at least 3 characters).", "full_name")
    problem = validate_username(username)
    if problem:
        return _json_error(problem, "username")
    problem = validate_email(email)
    if problem:
        return _json_error(problem, "email")
    problem = validate_password(password)
    if problem:
        return _json_error(problem, "password")
    if password != confirm:
        return _json_error("Passwords do not match.", "confirm_password")

    try:
        result = register_user(
            full_name=full_name,
            username=username,
            email=email,
            password=password,
            ip=client_ip(),
        )
    except AuthProblem as problem_error:
        return _json_error(problem_error.message, problem_error.field, problem_error.status)

    if result.get("pending_confirmation"):
        return jsonify(
            {
                "ok": True,
                "message": result["message"],
                "redirect": url_for("auth.login", message="Account created. Confirm your Gmail address, then sign in."),
            }
        )

    try:
        authenticate(normalise_username(username), password, client_ip(), False)
    except AuthProblem:
        return jsonify(
            {
                "ok": True,
                "message": "Account created. Please sign in.",
                "redirect": url_for("auth.login", message="Account created. Please sign in."),
            }
        )

    return jsonify(
        {
            "ok": True,
            "message": "Account created. You are now signed in as an ATC Controller.",
            "redirect": url_for("dashboard.index"),
        }
    )


@bp.get("/api/auth/check-username")
def api_check_username():
    value = normalise_username(request.args.get("value", ""))
    problem = validate_username(value)
    if problem:
        return jsonify({"ok": True, "available": False, "error": problem})
    with read_session() as db:
        exists = db.query(Profile).filter(Profile.username == value).first() is not None
    return jsonify(
        {
            "ok": True,
            "available": not exists,
            "error": "This username is already taken." if exists else "",
        }
    )


@bp.get("/api/auth/check-email")
def api_check_email():
    value = normalise_email(request.args.get("value", ""))
    problem = validate_email(value)
    if problem:
        return jsonify({"ok": True, "available": False, "error": problem})
    with read_session() as db:
        exists = db.query(Profile).filter(Profile.email == value).first() is not None
    return jsonify(
        {
            "ok": True,
            "available": not exists,
            "error": "An account may already exist with this email. Try signing in or recovering your account."
            if exists
            else "",
        }
    )


@bp.post("/api/auth/forgot")
def api_forgot():
    payload = request.get_json(silent=True) or {}
    email = str(payload.get("email", "")).strip()
    problem = validate_email(email)
    if problem:
        return _json_error(problem, "email")
    try:
        result = request_password_reset(email, current_app.config["APP_BASE_URL"], client_ip())
    except AuthProblem as problem_error:
        return _json_error(problem_error.message, None, problem_error.status)
    return jsonify({"ok": True, **result})


@bp.post("/api/auth/reset")
def api_reset():
    payload = request.get_json(silent=True) or {}
    password = str(payload.get("password", ""))
    confirm = str(payload.get("confirm_password", ""))
    token = str(payload.get("token", "")).strip()
    access_token = str(payload.get("access_token", "")).strip()

    problem = validate_password(password)
    if problem:
        return _json_error(problem, "password")
    if password != confirm:
        return _json_error("Passwords do not match.", "confirm_password")

    if access_token:
        from .. import supabase_auth

        try:
            supabase_auth.update_password(access_token, password)
        except supabase_auth.AuthError as exc:
            return _json_error(exc.message, None, 400)
        return jsonify({"ok": True, "message": "Password updated. Please sign in.", "redirect": url_for("auth.login")})

    if not token:
        return _json_error("The recovery link is invalid or has expired. Request a new one.")

    try:
        apply_local_reset(token, password)
    except AuthProblem as problem_error:
        return _json_error(problem_error.message, None, problem_error.status)
    return jsonify(
        {"ok": True, "message": "Password updated. Please sign in.", "redirect": url_for("auth.login")}
    )


@bp.get("/api/auth/me")
def api_me():
    user = current_user()
    if not user:
        return jsonify({"ok": False, "error": "Not signed in.", "auth": True}), 401
    from ..auth import profile_public

    return jsonify({"ok": True, "user": profile_public(user)})
