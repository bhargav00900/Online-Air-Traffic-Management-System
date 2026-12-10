"""Database engine, session handling and initialisation."""

from contextlib import contextmanager

from flask import current_app
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from .models import Base


class Database:
    def __init__(self, uri: str):
        connect_args = {}
        kwargs = {"pool_pre_ping": True, "future": True}
        if uri.startswith("sqlite"):
            connect_args = {"check_same_thread": False}
            kwargs["connect_args"] = connect_args
            kwargs["pool_size"] = 5
            kwargs["max_overflow"] = 10
            kwargs["poolclass"] = __import__("sqlalchemy.pool", fromlist=["QueuePool"]).QueuePool
        self.engine = create_engine(uri, **kwargs)
        if uri.startswith("sqlite"):

            @event.listens_for(self.engine, "connect")
            def _sqlite_pragma(dbapi_conn, _record):  # pragma: no cover - driver hook
                cur = dbapi_conn.cursor()
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA journal_mode=WAL")
                cur.close()

        self.session_factory = sessionmaker(bind=self.engine, expire_on_commit=False, future=True)

    def create_all(self):
        Base.metadata.create_all(self.engine)


@contextmanager
def session_scope():
    """Transactional scope: commit on success, rollback on error, always close."""
    db: Database = current_app.extensions["db"]
    session = db.session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Database:
    return current_app.extensions["db"]
