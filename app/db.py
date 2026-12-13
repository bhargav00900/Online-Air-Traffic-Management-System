"""Database engine, session handling and initialisation."""

import os
import ssl
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g, has_request_context
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from .config import VERCEL_RUNTIME
from .models import Base

CERT_DIR = Path(__file__).resolve().parent.parent / "certs"
# Public Supabase root CA (no private key). See certs/README.md.
DEFAULT_CA_BUNDLE = CERT_DIR / "prod-ca-2021.crt"


def ca_bundle_path() -> str:
    """Path of the Supabase root CA, or an empty string."""
    bundle = os.getenv("PG_SSL_CA_BUNDLE", "").strip()
    if not bundle and DEFAULT_CA_BUNDLE.exists():
        bundle = DEFAULT_CA_BUNDLE.as_posix()
    return bundle


def ssl_verification_enabled() -> bool:
    return str(os.getenv("PG_SSL_VERIFY", "1")).strip().lower() not in {"0", "false", "no", "off"}


def postgres_ssl_context():
    """TLS context that verifies the Supabase pooler.

    The pooler certificate is issued by Supabase's own root CA, so the system
    trust store is not enough. The pinned root is added next to the public CAs;
    chain, host name, date and revocation checks stay on.
    """
    bundle = ca_bundle_path()
    ctx = ssl.create_default_context(cafile=bundle or None)
    if bundle:
        ctx.load_default_certs()
    # Supabase's intermediate CA has no keyUsage extension. OpenSSL strict mode
    # (on by default from Python 3.13) rejects it. Verification stays on.
    ctx.verify_flags &= ~ssl.VERIFY_X509_STRICT
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


class Database:
    def __init__(self, uri: str):
        connect_args = {}
        # A Supabase pooler connection costs about two seconds to open, and a
        # pre-ping adds one network round trip to every request. Connections are
        # therefore kept small in number and reused: one per request, recycled
        # well before the pooler drops an idle session.
        kwargs = {"future": True}
        if uri.startswith("sqlite"):
            connect_args = {"check_same_thread": False}
            kwargs["connect_args"] = connect_args
            kwargs["pool_size"] = 5
            kwargs["max_overflow"] = 10
            kwargs["poolclass"] = __import__("sqlalchemy.pool", fromlist=["QueuePool"]).QueuePool
        else:
            # Supabase requires TLS. Verification is on by default; PG_SSL_VERIFY=0
            # keeps only the encryption, for a network with a proxy that you
            # cannot add to the trust store.
            if "+psycopg" in uri:
                # libpq checks the chain and the host name, and sends a whole
                # query in one round trip (pg8000 needs three).
                connect_args = {
                    "sslmode": "verify-full" if ssl_verification_enabled() else "require",
                    "connect_timeout": 10,
                    "application_name": "oatms",
                }
                bundle = ca_bundle_path()
                if ssl_verification_enabled() and bundle:
                    connect_args["sslrootcert"] = bundle
            else:
                connect_args = {
                    "ssl_context": postgres_ssl_context() if ssl_verification_enabled() else True
                }
            kwargs["connect_args"] = connect_args
            # The Supabase pooler allows a small number of clients in session
            # mode (15 by default). The read and the write engine share that
            # budget, so both pools stay small.
            kwargs["pool_size"] = 4
            kwargs["max_overflow"] = 2
            kwargs["pool_timeout"] = 15
            kwargs["pool_recycle"] = 600
            # A pre-ping is one extra network round trip on every checkout. The
            # pool recycles connections before the pooler closes an idle session.
            # A suspended function can resume with idle connections already closed.
            kwargs["pool_pre_ping"] = VERCEL_RUNTIME
            # Reuse the most recently active socket after a burst of concurrent requests.
            kwargs["pool_use_lifo"] = VERCEL_RUNTIME
        self.engine = create_engine(uri, **kwargs)
        if uri.startswith("sqlite"):

            @event.listens_for(self.engine, "connect")
            def _sqlite_pragma(dbapi_conn, _record):  # pragma: no cover - driver hook
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA journal_mode=WAL")
                cur.close()

        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)
        # Reads run in autocommit on the same pool. Opening a transaction costs
        # two extra network round trips (BEGIN and COMMIT) per request, which is
        # noticeable on a remote Supabase pooler.
        try:
            self.read_engine = self.engine.execution_options(isolation_level="AUTOCOMMIT")
        except Exception:  # noqa: BLE001 - fall back to the normal engine
            self.read_engine = self.engine
        self.read_session_factory = sessionmaker(
            bind=self.read_engine, expire_on_commit=False, future=True
        )

    def create_all(self):
        Base.metadata.create_all(self.engine)


def _request_session(db: Database):
    """One session (and therefore one pooled connection) per request.

    Each page used to open a session for the current user, one for the user
    preferences, one for the unread alert count and one for the page itself.
    Every Supabase pooler checkout costs a network round trip, so the whole
    request now shares a single connection. The session is closed by
    ``close_request_session`` when the request ends.
    """
    session = getattr(g, "_db_session", None)
    if session is None:
        session = db.session_factory()
        g._db_session = session
    return session


def _request_read_session(db: Database):
    """Shared autocommit session (one pool connection) for read-only queries."""
    session = getattr(g, "_db_read_session", None)
    if session is None:
        session = db.read_session_factory()
        g._db_read_session = session
    return session


@contextmanager
def session_scope():
    """Transactional scope: commit on success, rollback on error, always close."""
    db: Database = current_app.extensions["db"]
    if has_request_context():
        session = _request_session(db)
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        return
    session = db.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def read_session():
    """Read-only access to the shared request session.

    No commit is issued, so a read costs one network round trip instead of
    three (begin, query, commit). Writes must still use ``session_scope``.
    """
    db: Database = current_app.extensions["db"]
    if has_request_context():
        yield _request_read_session(db)
        return
    session = db.read_session_factory()
    try:
        yield session
    finally:
        session.close()


def close_request_session(_exc=None) -> None:
    """Release the shared request session and its connection.

    This runs from ``teardown_appcontext``, where the request context is gone
    already, so it must not test for one: it only looks at ``g``.
    """
    for key in ("_db_session", "_db_read_session"):
        session = g.pop(key, None)
        if session is not None:
            try:
                session.close()
            except Exception:  # noqa: BLE001 - teardown must never raise
                pass


def get_db() -> Database:
    return current_app.extensions["db"]
