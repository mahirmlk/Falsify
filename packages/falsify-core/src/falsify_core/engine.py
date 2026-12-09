"""Database engine/session factories shared by API and worker."""

from __future__ import annotations

import os
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker


def database_url() -> str:
    url = os.environ.get("FALSIFY_DATABASE_URL", "").strip()
    if url:
        # Accept plain postgresql:// in docs; SQLAlchemy 2 needs the psycopg dialect name.
        if url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://"):]
        return url
    path = Path(os.environ.get("FALSIFY_DB_PATH", "data/falsify.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{path.as_posix()}"


def make_engine(url: str | None = None):
    url = url or database_url()
    kwargs: dict = {"future": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    else:
        # PostgreSQL: recycle stale pooled connections after deploys/restarts.
        # Size the pool for the API threadpool plus worker loops sharing one
        # database; the SQLAlchemy default (5+10) starves concurrent reads
        # (measured in the P07 perf baseline: pool-checkout timeouts).
        kwargs["pool_pre_ping"] = True
        kwargs["pool_size"] = 20
        kwargs["max_overflow"] = 20
    if url.startswith("sqlite") and url != "sqlite://":
        # Larger pool for file databases: pooled connections are cheaper to
        # reuse than to create, and creating WAL connections mid-run is the
        # flaky path on Windows ("unable to open database file").
        kwargs.setdefault("pool_size", 10)
        kwargs.setdefault("max_overflow", 10)
    engine = create_engine(url, **kwargs)
    if url.startswith("sqlite"):
        from sqlalchemy import event

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_connection, _record):
            import time as _time

            cursor = dbapi_connection.cursor()
            try:
                # NOTE: journal_mode=WAL is deliberately not forced here.
                # On Windows filesystems the -wal/-shm side files produced
                # intermittent SQLITE_CANTOPEN failures during long trial
                # batches. The default rollback journal plus busy_timeout
                # is slower but stable for the local/dev database;
                # production deployments use PostgreSQL.
                cursor.execute("PRAGMA busy_timeout=30000")
                cursor.execute("PRAGMA foreign_keys=ON")
            finally:
                cursor.close()
            _ = _time

    return engine


def make_session_factory(engine):
    return sessionmaker(bind=engine, expire_on_commit=False, future=True)


def init_db(engine) -> None:
    from . import db as _db  # noqa: F401  (register models)

    _db.Base.metadata.create_all(engine)
    # Pre-warm the connection pool so later concurrent checkouts reuse open
    # files instead of creating new database connections mid-trial.
    try:
        pool = engine.pool
        opened = []
        for _ in range(min(10, getattr(pool, "size", lambda: 0)() or 0)):
            opened.append(engine.connect())
        for conn in opened:
            conn.close()
    except Exception:
        pass
