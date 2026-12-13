"""OATMS application factory.

Online Air Traffic Management System - an educational simulation.
"""

from __future__ import annotations

import logging
import secrets
from datetime import datetime, timedelta, timezone
from tempfile import gettempdir

from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from flask.sessions import SecureCookieSessionInterface

from .config import INSTANCE_DIR, VERCEL_RUNTIME, Config
from .db import Database, get_db, read_session, session_scope
from .models import utcnow


class OatmsSessionInterface(SecureCookieSessionInterface):
    """Emit per-session cookie expiry without mutating app config."""

    def save_session(self, app, session, response):
        # Public assets must never refresh or deliver a user's signed cookie.
        if request.endpoint == "static" and response.status_code in {200, 206, 304}:
            return
        super().save_session(app, session, response)

    def get_expiration_time(self, app, session):
        if not session.permanent:
            return None
        expires_at = session.get("expires_at")
        if expires_at is not None:
            return datetime.fromtimestamp(int(expires_at), tz=timezone.utc)
        from .auth import LOCAL_SESSION_HOURS, REMEMBER_DAYS

        ttl = timedelta(days=REMEMBER_DAYS) if session.get("remember") else timedelta(hours=LOCAL_SESSION_HOURS)
        return datetime.now(timezone.utc) + ttl


def create_app(config_object: type = Config) -> Flask:
    app = Flask(__name__, instance_path=gettempdir() if VERCEL_RUNTIME else str(INSTANCE_DIR))
    app.config.from_object(config_object)
    app.session_interface = OatmsSessionInterface()

    proxy_count = int(app.config.get("PROXY_FIX_COUNT", 0) or 0)
    if proxy_count > 0:
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=proxy_count, x_proto=1, x_host=1)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    uri = app.config["SQLALCHEMY_DATABASE_URI"]
    if VERCEL_RUNTIME:
        if app.config["AUTH_MODE"] != "supabase" or not uri.startswith("postgresql+"):
            raise RuntimeError("Vercel requires Supabase authentication and a PostgreSQL DATABASE_URL.")
        if not app.config["SECRET_KEY"] or app.config["SECRET_KEY"].startswith("oatms-dev-only"):
            raise RuntimeError("Set a private, persistent SECRET_KEY in the Vercel environment.")
    if app.config["AUTH_MODE"] == "supabase":
        if not uri or (uri.startswith("sqlite") and not app.testing):
            raise RuntimeError("Supabase mode requires a PostgreSQL DATABASE_URL.")
        if not (app.config["SUPABASE_URL"] and app.config["SUPABASE_ANON_KEY"]):
            if VERCEL_RUNTIME:
                raise RuntimeError("Set SUPABASE_URL and SUPABASE_ANON_KEY in the Vercel environment.")
            app.logger.warning(
                "AUTH_MODE=supabase but Supabase settings are missing. Falling back to local authentication."
            )
            app.config["AUTH_MODE"] = "local"
    if app.config["SECRET_KEY"].startswith("oatms-dev-only"):
        app.logger.warning("Using the development SECRET_KEY. Set SECRET_KEY in the environment for production.")

    if app.config["AUTH_MODE"] == "local":
        INSTANCE_DIR.mkdir(parents=True, exist_ok=True)
    database = Database(uri)
    app.extensions["db"] = database
    if not VERCEL_RUNTIME:
        database.create_all()

    _register_blueprints(app)
    _register_hooks(app)
    _register_template_helpers(app)
    _register_error_handlers(app)
    _register_cli(app)
    if not VERCEL_RUNTIME:
        _maybe_seed(app)
        _start_monitor(app)

    return app


def _acquire_monitor_lock(app: Flask) -> bool:
    """Ensure at most one worker process per host runs the background monitor."""
    import os

    lock_path = INSTANCE_DIR / "monitor.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(lock_path, "a+", encoding="utf-8")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            if not handle.read(1):
                handle.write("1")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return False
    app.extensions["monitor_lock"] = handle
    return True


def _start_monitor(app: Flask) -> None:
    """Re-evaluate alert conditions in the background.

    Running the scan from the background keeps every page a pure read. Only
    one worker per host takes the monitor lock; on Postgres, scans are also
    coordinated with an advisory lock.
    """
    import threading
    import time

    if not app.config.get("MONITOR_ENABLED", True) or app.config.get("TESTING", False):
        return
    if not _acquire_monitor_lock(app):
        app.logger.info("Background alert scan handled by another worker.")
        return

    def loop():
        from .services.monitor import INTERVAL_SECONDS, run_scan

        while True:
            try:
                with app.app_context():
                    run_scan(force=False, background=True)
            except Exception as exc:  # noqa: BLE001 - the monitor must not crash
                app.logger.warning("Background alert scan failed: %s", exc)
            time.sleep(INTERVAL_SECONDS)

    threading.Thread(target=loop, name="oatms-monitor", daemon=True).start()


def _register_blueprints(app: Flask) -> None:
    from .routes.admin import bp as admin_bp
    from .routes.alerts import bp as alerts_bp
    from .routes.atc import bp as atc_bp
    from .routes.auth_routes import bp as auth_bp
    from .routes.dashboard import bp as dashboard_bp
    from .routes.flights import bp as flights_bp
    from .routes.logs import bp as logs_bp
    from .routes.radar import bp as radar_bp
    from .routes.reports import bp as reports_bp
    from .routes.runways import bp as runways_bp
    from .routes.settings import bp as settings_bp
    from .routes.weather import bp as weather_bp

    for blueprint in (
        auth_bp,
        dashboard_bp,
        flights_bp,
        runways_bp,
        radar_bp,
        atc_bp,
        weather_bp,
        alerts_bp,
        reports_bp,
        logs_bp,
        admin_bp,
        settings_bp,
    ):
        app.register_blueprint(blueprint)

    @app.get("/")
    def root():
        if session.get("uid"):
            return redirect(url_for("dashboard.index"))
        return redirect(url_for("auth.login"))

    @app.get("/healthz")
    def healthz():
        """Lightweight health probe for Render."""
        try:
            with read_session() as db:
                db.execute(__import__("sqlalchemy").text("SELECT 1"))
            return jsonify({"status": "ok", "time": utcnow().isoformat() + "Z"})
        except Exception as exc:  # noqa: BLE001
            return jsonify({"status": "error", "error": str(exc)[:120]}), 503


def _register_hooks(app: Flask) -> None:
    from .auth import csrf_token, current_preferences, current_user, refresh_supabase_session, shell_state
    from .db import close_request_session

    @app.teardown_appcontext
    def _close_db(exc):
        close_request_session(exc)

    @app.before_request
    def _before():
        if request.endpoint == "static":
            return
        session.permanent = True
        refresh_supabase_session()
        current_user()
        if request.method in {"POST", "PUT", "PATCH", "DELETE"} and request.path.startswith("/api/"):
            sent = request.headers.get("X-CSRF-Token", "")
            if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
                return jsonify({"ok": False, "error": "Your security token expired. Reload the page."}), 400

    @app.after_request
    def _headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if request.endpoint == "static" and response.status_code in {200, 206, 304}:
            response.headers["Cache-Control"] = "public, max-age=3600"
        else:
            response.headers["Cache-Control"] = "private, no-store"
        return response

    @app.context_processor
    def _inject():
        from .constants import NAV_ITEMS

        user = current_user()
        prefs = current_preferences() if user else None
        nav = []
        for endpoint, label, icon, admin_only in NAV_ITEMS:
            if admin_only and (not user or user.role != "admin"):
                continue
            nav.append(
                {
                    "endpoint": endpoint,
                    "label": label,
                    "icon": icon,
                    "active": request.endpoint == endpoint,
                }
            )
        unread = shell_state()[2] if user else 0
        return {
            "current_user": user,
            "prefs": prefs,
            "nav_items": nav,
            "unread_alerts": unread,
            "csrf_token": csrf_token,
            "auth_mode": app.config["AUTH_MODE"],
            "now_utc": datetime.now(timezone.utc),
            "app_version": "1.0.0",
        }


def _register_template_helpers(app: Flask) -> None:
    from .constants import CATEGORY_LABELS, RUNWAY_LABELS, STATUS_LABELS, ALLOWED_TRANSITIONS
    from .utils import fmt_day, fmt_dt, fmt_time, initials, to_local_input

    app.add_template_filter(fmt_dt, "dt")
    app.add_template_filter(fmt_time, "hm")
    app.add_template_filter(fmt_day, "day")
    app.add_template_filter(to_local_input, "dt_input")
    app.add_template_filter(initials, "initials")
    app.jinja_env.globals.update(
        STATUS_LABELS=STATUS_LABELS,
        RUNWAY_LABELS=RUNWAY_LABELS,
        CATEGORY_LABELS=CATEGORY_LABELS,
        ALLOWED_TRANSITIONS=ALLOWED_TRANSITIONS,
    )
    app.jinja_env.filters["status_label"] = lambda value: STATUS_LABELS.get(value, str(value).title())


def _register_error_handlers(app: Flask) -> None:
    def wants_json() -> bool:
        return request.path.startswith("/api/")

    @app.errorhandler(400)
    def _bad_request(error):
        if wants_json():
            return jsonify({"ok": False, "error": "The request could not be processed."}), 400
        return render_template("errors/error.html", code=400, title="Bad request",
                               message="The request could not be processed."), 400

    @app.errorhandler(403)
    def _forbidden(error):
        if wants_json():
            return jsonify({"ok": False, "error": "You do not have permission for this action."}), 403
        return render_template("errors/error.html", code=403, title="Access denied",
                               message="You do not have permission to open this page."), 403

    @app.errorhandler(404)
    def _not_found(error):
        if wants_json():
            return jsonify({"ok": False, "error": "Record or page not found."}), 404
        return render_template("errors/error.html", code=404, title="Not found",
                               message="The page or record you requested does not exist."), 404

    @app.errorhandler(413)
    def _too_large(error):
        return jsonify({"ok": False, "error": "Request body is too large."}), 413

    @app.errorhandler(429)
    def _limited(error):
        return jsonify({"ok": False, "error": "Too many requests. Please wait and try again."}), 429

    @app.errorhandler(500)
    def _server_error(error):
        app.logger.exception("Unhandled error on %s", request.path)
        if wants_json():
            return jsonify({"ok": False, "error": "An unexpected error occurred. The issue was logged."}), 500
        return render_template("errors/error.html", code=500, title="Something went wrong",
                               message="An unexpected error occurred. Please try again."), 500


def _register_cli(app: Flask) -> None:
    import click

    @app.cli.command("seed")
    @click.option("--force", is_flag=True, help="Delete existing demo records and reseed.")
    def seed_command(force: bool):
        """Load the fictional demonstration dataset."""
        from .seed import seed_demo

        with session_scope() as db:
            message = seed_demo(db, force=force)
        click.echo(message)

    @app.cli.command("create-admin")
    @click.argument("username")
    @click.argument("email")
    @click.argument("full_name")
    @click.password_option()
    def create_admin_command(username, email, full_name, password):
        """Create an administrator account (local auth mode)."""
        from .auth import hash_password
        from .models import Profile, UserPreference
        from .validators import normalise_email, normalise_username, validate_email, validate_password, validate_username

        for check, value in (
            (validate_username, username),
            (validate_email, email),
            (validate_password, password),
        ):
            problem = check(value)
            if problem:
                raise click.ClickException(problem)
        with session_scope() as db:
            if db.query(Profile).filter(Profile.username == normalise_username(username)).first():
                raise click.ClickException("Username already exists.")
            profile = Profile(
                username=normalise_username(username),
                email=normalise_email(email),
                full_name=full_name.strip(),
                role="admin",
                password_hash=hash_password(password),
            )
            db.add(profile)
            db.flush()
            db.add(UserPreference(user_id=profile.id))
        click.echo(f"Administrator {username} created.")


def _maybe_seed(app: Flask) -> None:
    if not app.config.get("SEED_DEMO_DATA"):
        return
    try:
        from .seed import is_seeded, seed_demo

        with app.app_context():
            with session_scope() as db:
                if not is_seeded(db):
                    message = seed_demo(db)
                    app.logger.info(message)
    except Exception as exc:  # noqa: BLE001 - seeding must never stop startup
        app.logger.warning("Demo seed skipped: %s", exc)


__all__ = ["create_app", "get_db"]
