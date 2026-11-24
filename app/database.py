import re

from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker, Session
from typing import Generator
from app import context
from app.config import settings

def engine_options(url: str) -> dict:
    """
    SQLite requires check_same_thread=False when used with FastAPI's async context.
    A database server (MariaDB) closes a connection idle longer than its wait_timeout (8 hours by default),
    and the pool handed such a connection out once more: after a night the first requests failed (3.13.2).
    Each connection is now tried before use, and renewed after an hour.
    """
    if url.startswith("sqlite"):
        return {"connect_args": {"check_same_thread": False}}
    return {"pool_pre_ping": True, "pool_recycle": 3600}


engine = create_engine(
    settings.db_url,
    # Echo SQL to stdout only in development — controlled via DB_URL prefix for now.
    echo=False,
    **engine_options(settings.db_url),
)

_NUMBER_RE = re.compile(r"-?[0-9]+([.][0-9]+)?")


def _as_number(text):
    """The same rule as the MariaDB expression in app/services/predicates.py."""
    if isinstance(text, str) and _NUMBER_RE.fullmatch(text):
        return float(text)
    return None


# Enable SQLite foreign-key enforcement (OFF by default in SQLite).
if settings.db_url.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_conn, _connection_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        # Several writers at once (the browser, the MCP server, a script): in WAL mode readers do not
        # block a writer nor a writer the readers, and a writer waits up to 10 s for another one instead
        # of failing at once with "database is locked". An in-memory database has no journal to change.
        if ":memory:" not in settings.db_url and "mode=memory" not in settings.db_url:
            cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA busy_timeout=10000")
        cursor.close()
        # SQLite folds the case of ASCII letters only. The text predicates
        # (app/services/predicates.py) call this function instead.
        dbapi_conn.create_function(
            "casefold", 1,
            lambda text: text.casefold() if isinstance(text, str) else text,
            deterministic=True,
        )
        # A property value as a number, or NULL when it is not one.
        dbapi_conn.create_function("as_number", 1, _as_number, deterministic=True)
        # The transactions are begun by _begin below, not by the driver.
        dbapi_conn.isolation_level = None

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

_COMMITTED = "committed"  # session.info: the session has committed once
_REQUEST = "request"      # session.info: the session of a request (get_db), not a helper's

if settings.db_url.startswith("sqlite"):

    @event.listens_for(SessionLocal, "after_begin")
    def _begin(session, _transaction, connection):
        """
        3.12.0 (found by the load test): the driver began a transaction only before a write, so every read
        of a request saw the database as it was at that moment, and a check (If-Match, a name taken) and
        the write after it were two steps another writer could come between. Now a session's transaction
        is SQLite's: a request that reads sees one state of the database (WAL keeps it for it), and one
        that may write takes the write lock at its start (BEGIN IMMEDIATE, waiting up to busy_timeout), so
        writers follow one another and what one checked holds until it commits. What a session reads
        after its commit (the answer) is read without the lock.
        """
        reads = context.current().reads_only or session.info.get(_COMMITTED)
        connection.exec_driver_sql("BEGIN" if reads else "BEGIN IMMEDIATE")

else:

    @event.listens_for(SessionLocal, "after_begin")
    def _lock_model(session, _transaction, connection):
        """
        3.13.2 (BL-53, found by the load test on MariaDB 11.7): writers of one model came between each
        other. Each one's snapshot was older than another's commit, so MariaDB refused its write ("Record
        has changed since last read", 1020: innodb_snapshot_isolation, on by default since 11.6), or two of
        them deadlocked on the model's row (1213: an insert holds it shared for its foreign key, the
        revision wants it exclusive). Now a request that may write locks its model's row first, before
        anything is read, as SQLite's BEGIN IMMEDIATE does for the whole database: the writers of a model
        follow one another, each sees what the one before committed, and the other models and all readers
        go on beside them. What a session reads after its commit (the answer) is read without the lock.
        """
        caller = context.current()
        if (session.info.get(_REQUEST) and not caller.reads_only and caller.model_id is not None
                and not session.info.get(_COMMITTED)):
            connection.exec_driver_sql("SELECT id FROM models WHERE id = %s FOR UPDATE", (caller.model_id,))


@event.listens_for(SessionLocal, "after_commit")
def _committed(session):
    session.info[_COMMITTED] = True


# MU-16 (3.11.0): every session records the changes it commits (app/services/change_log.py).
from app.services import change_log  # noqa: E402,F401


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency that yields a database session and closes it after use."""
    db = SessionLocal()
    db.info[_REQUEST] = True
    try:
        yield db
    finally:
        db.close()
