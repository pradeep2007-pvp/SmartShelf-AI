"""SQLite3 database connection manager, SQLAlchemy 2.0 engine/session factory, schema initializer, and backup utilities."""

from collections.abc import Generator
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
import threading
from typing import Any

from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from utils.config import PROJECT_ROOT, get_settings
from utils.exceptions import ConflictException, DatabaseException

SCHEMA_PATH = (PROJECT_ROOT / "database" / "schema.sql").resolve()


class Base(DeclarativeBase):
    """Shared SQLAlchemy 2.0 Declarative Base for all SmartShelf AI ORM models."""


_ENGINE_LOCK = threading.RLock()
_CACHED_URL: str | None = None
_CACHED_ENGINE: Engine | None = None
_CACHED_SESSION_FACTORY: sessionmaker[Session] | None = None


def _apply_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any = None) -> None:
    """Enforces SQLite foreign keys, busy timeout, and WAL persistence on every connection."""
    cursor = dbapi_connection.cursor()
    try:
        cursor.execute("PRAGMA foreign_keys = ON;")
        cursor.execute("PRAGMA busy_timeout = 5000;")
        db_path = get_sqlite_db_path()
        if str(db_path) != ":memory:":
            cursor.execute("PRAGMA journal_mode = WAL;")
            cursor.execute("PRAGMA synchronous = NORMAL;")
    finally:
        cursor.close()


def get_sqlite_db_path() -> Path:
    """Resolves the absolute SQLite3 database file path (`SmartShelf-AI/database/smartshelf.db` by default)."""
    settings = get_settings()
    raw_url = settings.resolved_database_url
    if raw_url.startswith("sqlite:///"):
        path_str = raw_url.removeprefix("sqlite:///")
        if path_str == ":memory:":
            return Path(":memory:")
        db_path = Path(path_str).resolve()
    else:
        db_path = (PROJECT_ROOT / "database" / "smartshelf.db").resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


def get_sqlalchemy_database_url() -> str:
    """Returns canonical absolute SQLAlchemy SQLite connection URL."""
    db_path = get_sqlite_db_path()
    if str(db_path) == ":memory:":
        return "sqlite:///:memory:"
    return f"sqlite:///{db_path.as_posix()}"


def get_sqlalchemy_engine() -> Engine:
    """Returns a cached SQLAlchemy Engine bound to the currently configured SQLite3 database."""
    global _CACHED_URL, _CACHED_ENGINE, _CACHED_SESSION_FACTORY
    url = get_sqlalchemy_database_url()
    with _ENGINE_LOCK:
        if _CACHED_ENGINE is not None and _CACHED_URL == url:
            return _CACHED_ENGINE

        if _CACHED_ENGINE is not None:
            _CACHED_ENGINE.dispose()

        engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30.0},
            future=True,
        )
        event.listen(engine, "connect", _apply_sqlite_pragmas)
        _CACHED_ENGINE = engine
        _CACHED_URL = url
        _CACHED_SESSION_FACTORY = sessionmaker(
            bind=engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            future=True,
        )
        return _CACHED_ENGINE


def get_session_factory() -> sessionmaker[Session]:
    """Returns the SQLAlchemy sessionmaker bound to the active SQLite3 Engine."""
    get_sqlalchemy_engine()
    assert _CACHED_SESSION_FACTORY is not None
    return _CACHED_SESSION_FACTORY


def reset_sqlalchemy_engine() -> None:
    """Disposes active SQLAlchemy engine pools cleanly (useful before deleting temp test DB files)."""
    global _CACHED_URL, _CACHED_ENGINE, _CACHED_SESSION_FACTORY
    with _ENGINE_LOCK:
        if _CACHED_ENGINE is not None:
            _CACHED_ENGINE.dispose()
        _CACHED_ENGINE = None
        _CACHED_URL = None
        _CACHED_SESSION_FACTORY = None


@contextmanager
def sqlalchemy_session() -> Generator[Session, None, None]:
    """Context manager yielding a SQLAlchemy Session with commit and automatic error rollback."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except IntegrityError as exc:
        session.rollback()
        raise ConflictException(
            message=f"Database integrity constraint failed: {exc.orig}",
        ) from exc
    except SQLAlchemyError as exc:
        session.rollback()
        raise DatabaseException(
            message=f"SQLite3 SQLAlchemy operation failed: {exc}",
        ) from exc
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_session() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a SQLAlchemy Session with transaction handling."""
    with sqlalchemy_session() as session:
        yield session


def create_sqlite_connection() -> sqlite3.Connection:
    """Opens a SQLite3 connection with row factory, WAL journaling, and foreign key enforcement."""
    db_path = get_sqlite_db_path()
    conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    if str(db_path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


@contextmanager
def db_transaction() -> Generator[sqlite3.Connection, None, None]:
    """Context manager providing an atomic SQLite3 transaction with automatic rollback on errors."""
    conn = create_sqlite_connection()
    try:
        yield conn
        conn.commit()
    except sqlite3.IntegrityError as exc:
        conn.rollback()
        raise ConflictException(
            message=f"Database integrity constraint failed: {exc}",
        ) from exc
    except sqlite3.Error as exc:
        conn.rollback()
        raise DatabaseException(
            message=f"SQLite3 operation failed: {exc}",
        ) from exc
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_db() -> Generator[sqlite3.Connection, None, None]:
    """FastAPI dependency yielding a SQLite3 connection with transaction handling."""
    with db_transaction() as conn:
        yield conn


def init_db() -> None:
    """Initializes all SQLite3 tables idempotently via schema.sql and SQLAlchemy metadata without overwriting existing data."""
    if not SCHEMA_PATH.exists():
        raise DatabaseException(f"Database schema file not found at {SCHEMA_PATH}")

    # Import ORM models before metadata.create_all so all 16 tables are registered on Base.metadata
    import models  # noqa: F401

    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = create_sqlite_connection()
    try:
        conn.executescript(schema_sql)
        prod_cols = {
            row["name"]
            for row in conn.execute("PRAGMA table_info(Products);").fetchall()
        }
        if "description" not in prod_cols:
            conn.execute(
                "ALTER TABLE Products ADD COLUMN description TEXT NOT NULL DEFAULT '';"
            )
        conn.commit()
    except sqlite3.Error as exc:
        conn.rollback()
        raise DatabaseException(f"Failed to initialize SQLite3 schema: {exc}") from exc
    finally:
        conn.close()

    try:
        engine = get_sqlalchemy_engine()
        Base.metadata.create_all(bind=engine)
    except SQLAlchemyError as exc:
        raise DatabaseException(f"Failed to verify SQLAlchemy ORM schema: {exc}") from exc


def list_database_tables() -> list[str]:
    """Returns all user table names present in the SQLite3 database."""
    conn = create_sqlite_connection()
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name;"
        ).fetchall()
        return [row["name"] for row in rows]
    finally:
        conn.close()


def check_database_health() -> bool:
    """Verifies SQLite3 + SQLAlchemy connectivity."""
    try:
        engine = get_sqlalchemy_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1;"))
        return True
    except (SQLAlchemyError, sqlite3.Error):
        return False


def create_database_backup(destination_path: Path | None = None) -> dict[str, Any]:
    """
    Creates a transactionally consistent online backup of the active SQLite3 database
    using sqlite3.Connection.backup() (safe even while WAL writes are active).
    """
    source_path = get_sqlite_db_path()
    if not source_path.exists():
        init_db()

    if destination_path is None:
        backups_dir = source_path.parent / "backups"
        backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        target = (backups_dir / f"smartshelf_backup_{stamp}.db").resolve()
    else:
        target = destination_path.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)

    src_conn = create_sqlite_connection()
    dst_conn = sqlite3.connect(str(target), timeout=30.0)
    try:
        src_conn.backup(dst_conn)
        dst_conn.commit()
    except sqlite3.Error as exc:
        raise DatabaseException(f"Failed to create SQLite3 database backup: {exc}") from exc
    finally:
        dst_conn.close()
        src_conn.close()

    return {
        "status": "backed_up",
        "source_database": source_path.name,
        "backup_file": str(target),
        "backup_filename": target.name,
        "size_bytes": target.stat().st_size,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
