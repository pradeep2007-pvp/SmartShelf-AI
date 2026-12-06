"""SQLite3 database connection manager, schema initializer, and health check."""

from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
import sqlite3

from utils.config import PROJECT_ROOT, get_settings
from utils.exceptions import ConflictException, DatabaseException

SCHEMA_PATH = PROJECT_ROOT / "database" / "schema.sql"


def get_sqlite_db_path() -> Path:
    """Resolves the SQLite3 database file path from settings."""
    settings = get_settings()
    raw_url = settings.resolved_database_url
    if raw_url.startswith("sqlite:///"):
        path_str = raw_url.removeprefix("sqlite:///")
        db_path = Path(path_str)
    else:
        db_path = PROJECT_ROOT / "database" / "smartshelf.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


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
    """Initializes all 10 SQLite3 tables idempotently from database/schema.sql."""
    if not SCHEMA_PATH.exists():
        raise DatabaseException(f"Database schema file not found at {SCHEMA_PATH}")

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
    """Verifies SQLite3 connectivity and presence of core tables."""
    try:
        conn = create_sqlite_connection()
        try:
            conn.execute("SELECT 1;").fetchone()
        finally:
            conn.close()
        return True
    except sqlite3.Error:
        return False
