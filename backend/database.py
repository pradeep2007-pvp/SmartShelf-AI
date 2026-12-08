"""Unified SQLite3 (local dev) and Turso libSQL (production) database manager, SQLAlchemy 2.0 session factory, and backup utilities."""

from collections.abc import Generator, Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import sqlite3
import threading
from typing import Any
from typing import Literal
from urllib.parse import urlsplit

import libsql
from sqlalchemy import Engine, create_engine, event, text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from utils.config import PROJECT_ROOT, get_settings
from utils.exceptions import ConflictException, DatabaseException
from utils.logging_utils import get_error_logger

logger = get_error_logger()

SCHEMA_PATH = (PROJECT_ROOT / "database" / "schema.sql").resolve()

REQUIRED_TABLES: tuple[str, ...] = (
    "Users",
    "Suppliers",
    "Products",
    "Batches",
    "Sales",
    "Sale_Items",
    "Stock_Movements",
    "Alerts",
    "Marketing_Campaigns",
    "AI_Recommendations",
    "Daily_Inventory_Summaries",
    "Stock_Rotation_History",
    "Prevention_Strategy_Items",
    "Semantic_Vector_Links",
    "Workflow_Execution_Logs",
    "Workflow_Stage_Logs",
    "Recipes",
    "Recipe_Ingredients",
    "Recipe_Ingredient_Alternatives",
    "Recipe_Combos",
    "Recipe_Combo_Items",
    "ML_Model_Versions",
    "Document_Import_Jobs",
    "Document_Field_Mappings",
    "Product_Import_Rows",
    "Workflow_Jobs",
    "Workflow_Job_Stages",
)

# Parent tables before child tables for FK-safe restore operations.
TABLE_RESTORE_ORDER: tuple[str, ...] = (
    "Users",
    "Suppliers",
    "Products",
    "Batches",
    "Sales",
    "Sale_Items",
    "Stock_Movements",
    "Alerts",
    "Marketing_Campaigns",
    "AI_Recommendations",
    "Daily_Inventory_Summaries",
    "Stock_Rotation_History",
    "Prevention_Strategy_Items",
    "Semantic_Vector_Links",
    "Workflow_Execution_Logs",
    "Workflow_Stage_Logs",
    "Recipes",
    "Recipe_Ingredients",
    "Recipe_Ingredient_Alternatives",
    "Recipe_Combos",
    "Recipe_Combo_Items",
    "ML_Model_Versions",
    "Document_Import_Jobs",
    "Document_Field_Mappings",
    "Product_Import_Rows",
    "Workflow_Jobs",
    "Workflow_Job_Stages",
)


class Base(DeclarativeBase):
    """Shared SQLAlchemy 2.0 Declarative Base for all SmartShelf AI ORM models."""


_ENGINE_LOCK = threading.RLock()
_CACHED_ENGINE_KEY: tuple[str, str, str] | None = None
_CACHED_ENGINE: Engine | None = None
_CACHED_SESSION_FACTORY: sessionmaker[Session] | None = None


def _quote_identifier(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'


def _translate_libsql_exception(exc: Exception) -> sqlite3.Error:
    """Translates libsql / Hrana exceptions into standard sqlite3 DB-API exceptions."""
    if isinstance(exc, sqlite3.Error):
        return exc
    msg = str(exc)
    upper = msg.upper()
    if (
        "CONSTRAINT FAILED" in upper
        or "UNIQUE CONSTRAINT" in upper
        or "FOREIGN KEY CONSTRAINT" in upper
        or "CHECK CONSTRAINT" in upper
        or "NOT NULL CONSTRAINT" in upper
        or "PRIMARY KEY" in upper
    ):
        return sqlite3.IntegrityError(msg)
    if "NO SUCH TABLE" in upper or "NO SUCH COLUMN" in upper or "HRANA" in upper:
        return sqlite3.OperationalError(msg)
    return sqlite3.DatabaseError(msg)


class _LibSQLRow(Sequence[Any]):
    """sqlite3.Row-compatible sequence + key-indexed row wrapper for libsql tuples."""

    __slots__ = ("_keys", "_values", "_index")

    def __init__(self, keys: tuple[str, ...], values: tuple[Any, ...]) -> None:
        self._keys = keys
        self._values = values
        index: dict[str, int] = {}
        for idx, name in enumerate(keys):
            index.setdefault(name, idx)
            index.setdefault(name.lower(), idx)
        self._index = index

    def keys(self) -> list[str]:
        return list(self._keys)

    def get(self, key: str, default: Any = None) -> Any:
        idx = self._index.get(key)
        if idx is None:
            idx = self._index.get(key.lower())
        return self._values[idx] if idx is not None else default

    def __getitem__(self, item: int | slice | str) -> Any:  # type: ignore[override]
        if isinstance(item, (int, slice)):
            return self._values[item]
        if isinstance(item, str):
            idx = self._index.get(item)
            if idx is None:
                idx = self._index.get(item.lower())
            if idx is None:
                raise KeyError(item)
            return self._values[idx]
        raise TypeError(f"Row indices must be integers, slices, or strings, not {type(item).__name__}")

    def __iter__(self) -> Iterator[Any]:
        return iter(self._values)

    def __len__(self) -> int:
        return len(self._values)

    def __contains__(self, value: object) -> bool:
        return value in self._values

    def __eq__(self, other: object) -> bool:
        if isinstance(other, _LibSQLRow):
            return self._keys == other._keys and self._values == other._values
        if isinstance(other, tuple):
            return self._values == other
        return NotImplemented

    def __repr__(self) -> str:
        return f"_LibSQLRow({dict(self)!r})"


def _split_sql_statements(sql_script: str) -> list[str]:
    """Splits a SQL script safely into executable statements using sqlite3.complete_statement."""
    statements: list[str] = []
    buffer: list[str] = []
    for line in sql_script.splitlines(keepends=True):
        stripped = line.strip()
        if not buffer and (not stripped or stripped.startswith("--")):
            continue
        buffer.append(line)
        candidate = "".join(buffer)
        if sqlite3.complete_statement(candidate):
            cleaned = candidate.strip()
            if cleaned and cleaned != ";":
                statements.append(cleaned)
            buffer.clear()
    remainder = "".join(buffer).strip()
    if remainder and remainder != ";":
        statements.append(remainder)
    return statements


class _LibSQLCursorProxy:
    """DB-API 2.0 compatible cursor wrapper normalizing rows and exceptions for libsql."""

    def __init__(self, cursor: Any, row_factory: Any = None) -> None:
        self._cursor = cursor
        self._row_factory = row_factory

    @property
    def description(self) -> Any:
        return self._cursor.description

    @property
    def lastrowid(self) -> int | None:
        return self._cursor.lastrowid

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def arraysize(self) -> int:
        return self._cursor.arraysize

    @arraysize.setter
    def arraysize(self, value: int) -> None:
        self._cursor.arraysize = value

    def _wrap_row(self, row: Any) -> Any:
        if row is None:
            return None
        if self._row_factory is None:
            return tuple(row) if not isinstance(row, tuple) else row
        if self._row_factory in (sqlite3.Row, _LibSQLRow):
            desc = self._cursor.description or ()
            keys = tuple(col[0] for col in desc)
            values = tuple(row) if not isinstance(row, tuple) else row
            return _LibSQLRow(keys, values)
        return self._row_factory(self, row)

    def execute(self, sql: str, parameters: Any = ()) -> "_LibSQLCursorProxy":
        try:
            if parameters:
                self._cursor.execute(sql, parameters)
            else:
                self._cursor.execute(sql)
            return self
        except Exception as exc:
            raise _translate_libsql_exception(exc) from exc

    def executemany(self, sql: str, seq_of_parameters: Sequence[Any]) -> "_LibSQLCursorProxy":
        try:
            self._cursor.executemany(sql, list(seq_of_parameters))
            return self
        except Exception as exc:
            raise _translate_libsql_exception(exc) from exc

    def executescript(self, sql_script: str) -> "_LibSQLCursorProxy":
        for stmt in _split_sql_statements(sql_script):
            upper = stmt.strip().upper()
            if upper.startswith("PRAGMA JOURNAL_MODE") or upper.startswith("PRAGMA SYNCHRONOUS") or upper.startswith("PRAGMA BUSY_TIMEOUT"):
                continue
            self.execute(stmt)
        return self

    def fetchone(self) -> Any:
        try:
            return self._wrap_row(self._cursor.fetchone())
        except Exception as exc:
            raise _translate_libsql_exception(exc) from exc

    def fetchmany(self, size: int | None = None) -> list[Any]:
        try:
            rows = self._cursor.fetchmany(self.arraysize if size is None else size)
            return [self._wrap_row(r) for r in rows]
        except Exception as exc:
            raise _translate_libsql_exception(exc) from exc

    def fetchall(self) -> list[Any]:
        try:
            rows = self._cursor.fetchall()
            return [self._wrap_row(r) for r in rows]
        except Exception as exc:
            raise _translate_libsql_exception(exc) from exc

    def setinputsizes(self, _sizes: Any) -> None:
        return None

    def setoutputsize(self, _size: Any, _column: Any = None) -> None:
        return None

    def close(self) -> None:
        self._cursor.close()

    def __iter__(self) -> Iterator[Any]:
        while True:
            row = self.fetchone()
            if row is None:
                break
            yield row


class _LibSQLConnectionProxy:
    """DB-API 2.0 connection wrapper bridging libsql (Turso) to sqlite3/SQLAlchemy semantics."""

    def __init__(self, raw_conn: Any, *, row_factory: Any = None) -> None:
        self._conn = raw_conn
        self.row_factory = row_factory

    @property
    def in_transaction(self) -> bool:
        return bool(getattr(self._conn, "in_transaction", False))

    @property
    def isolation_level(self) -> Any:
        return getattr(self._conn, "isolation_level", "DEFERRED")

    @isolation_level.setter
    def isolation_level(self, value: Any) -> None:
        if hasattr(self._conn, "isolation_level"):
            self._conn.isolation_level = value

    def cursor(self) -> _LibSQLCursorProxy:
        try:
            return _LibSQLCursorProxy(self._conn.cursor(), row_factory=self.row_factory)
        except Exception as exc:
            raise _translate_libsql_exception(exc) from exc

    def execute(self, sql: str, parameters: Any = ()) -> _LibSQLCursorProxy:
        cur = self.cursor()
        return cur.execute(sql, parameters)

    def executemany(self, sql: str, seq_of_parameters: Sequence[Any]) -> _LibSQLCursorProxy:
        cur = self.cursor()
        return cur.executemany(sql, seq_of_parameters)

    def executescript(self, sql_script: str) -> _LibSQLCursorProxy:
        cur = self.cursor()
        return cur.executescript(sql_script)

    def commit(self) -> None:
        try:
            self._conn.commit()
        except Exception as exc:
            raise _translate_libsql_exception(exc) from exc

    def rollback(self) -> None:
        try:
            if getattr(self._conn, "in_transaction", True):
                self._conn.rollback()
        except Exception as exc:
            msg = str(exc).lower()
            if "no transaction" in msg or "cannot rollback" in msg:
                return
            raise _translate_libsql_exception(exc) from exc

    def create_function(self, *_args: Any, **_kwargs: Any) -> None:
        # SQLAlchemy's pysqlite dialect calls create_function("regexp", ...);
        # remote libSQL does not accept Python UDF registration and works without it.
        return None

    def close(self) -> None:
        try:
            self._conn.close()
        except Exception:
            pass


def get_database_backend() -> Literal["turso", "sqlite"]:
    """
    Determines the active database backend from runtime configuration.
    Raises an explicit DatabaseException if production mode lacks Turso credentials
    or if TURSO_DATABASE_URL is configured without TURSO_AUTH_TOKEN.
    """
    settings = get_settings()
    turso_url = settings.resolved_turso_url
    turso_token = settings.resolved_turso_token

    if turso_url:
        if not turso_token:
            raise DatabaseException(
                "Turso configuration error: TURSO_AUTH_TOKEN must be set when TURSO_DATABASE_URL is configured."
            )
        return "turso"

    if settings.is_production:
        raise DatabaseException(
            "Production database configuration error: TURSO_DATABASE_URL and TURSO_AUTH_TOKEN must be set when ENVIRONMENT=production."
        )

    return "sqlite"


def is_turso_database() -> bool:
    """Returns True when the configured backend is remote Turso (libSQL)."""
    return get_database_backend() == "turso"


def get_database_host() -> str:
    """Returns non-sensitive database hostname (e.g. Turso host) or 'local-sqlite'."""
    settings = get_settings()
    if settings.resolved_turso_url:
        parsed = urlsplit(settings.resolved_turso_url)
        return parsed.hostname or settings.resolved_turso_url
    return "local-sqlite"


def get_sqlite_db_path() -> Path:
    """Resolves the local SQLite3 database file path (`SmartShelf-AI/database/smartshelf.db` by default)."""
    settings = get_settings()
    raw_url = settings.resolved_database_url
    if raw_url.startswith("sqlite:///"):
        path_str = raw_url.removeprefix("sqlite:///")
        if path_str == ":memory:":
            return Path(":memory:")
        db_path = Path(path_str).resolve()
    else:
        db_path = (PROJECT_ROOT / "database" / "smartshelf.db").resolve()
    if not settings.is_turso_configured and not settings.is_production:
        db_path.parent.mkdir(parents=True, exist_ok=True)
    return db_path


def get_sqlalchemy_database_url() -> str:
    """Returns canonical connection descriptor for SQLAlchemy (without exposing Turso auth secrets)."""
    if get_database_backend() == "turso":
        return get_settings().resolved_turso_url
    db_path = get_sqlite_db_path()
    if str(db_path) == ":memory:":
        return "sqlite:///:memory:"
    return f"sqlite:///{db_path.as_posix()}"


def _connect_turso_raw() -> Any:
    settings = get_settings()
    turso_url = settings.resolved_turso_url
    turso_token = settings.resolved_turso_token
    if not turso_url or not turso_token:
        raise DatabaseException(
            "Turso configuration error: TURSO_DATABASE_URL and TURSO_AUTH_TOKEN are required."
        )
    try:
        raw_conn = libsql.connect(
            database=turso_url,
            auth_token=turso_token,
            timeout=30.0,
        )
        return raw_conn
    except Exception as exc:
        raise DatabaseException(
            f"Failed to connect to Turso database: {exc}"
        ) from exc


def create_db_connection(*, use_row_factory: bool = True) -> sqlite3.Connection | _LibSQLConnectionProxy:
    """Opens a database connection routed to Turso (cloud) or SQLite3 (local dev)."""
    backend = get_database_backend()
    if backend == "turso":
        raw_conn = _connect_turso_raw()
        proxy = _LibSQLConnectionProxy(
            raw_conn,
            row_factory=_LibSQLRow if use_row_factory else None,
        )
        try:
            proxy.execute("PRAGMA foreign_keys = ON;")
        except sqlite3.Error:
            pass
        return proxy

    db_path = get_sqlite_db_path()
    conn = sqlite3.connect(str(db_path), timeout=30.0, check_same_thread=False)
    if use_row_factory:
        conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA busy_timeout = 5000;")
    if str(db_path) != ":memory:":
        conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA synchronous = NORMAL;")
    return conn


def create_sqlite_connection() -> sqlite3.Connection | _LibSQLConnectionProxy:
    """Backward-compatible connection factory automatically selecting Turso or local SQLite."""
    return create_db_connection(use_row_factory=True)


def _apply_sqlite_pragmas(dbapi_connection: Any, _connection_record: Any = None) -> None:
    """Enforces foreign keys (and WAL/timeout on local SQLite files only)."""
    cursor = dbapi_connection.cursor()
    try:
        try:
            cursor.execute("PRAGMA foreign_keys = ON;")
        except Exception:
            pass
        if isinstance(dbapi_connection, sqlite3.Connection):
            cursor.execute("PRAGMA busy_timeout = 5000;")
            db_path = get_sqlite_db_path()
            if str(db_path) != ":memory:":
                cursor.execute("PRAGMA journal_mode = WAL;")
                cursor.execute("PRAGMA synchronous = NORMAL;")
    finally:
        cursor.close()


def _create_sqlalchemy_turso_connection() -> _LibSQLConnectionProxy:
    # SQLAlchemy pysqlite dialect expects tuple rows (row_factory=None).
    return _LibSQLConnectionProxy(_connect_turso_raw(), row_factory=None)


def _build_engine_cache_key() -> tuple[str, str, str]:
    backend = get_database_backend()
    if backend == "turso":
        settings = get_settings()
        token_digest = hashlib.sha256(settings.resolved_turso_token.encode("utf-8")).hexdigest()[:16]
        return ("turso", settings.resolved_turso_url, token_digest)
    return ("sqlite", get_sqlalchemy_database_url(), "")


def get_sqlalchemy_engine() -> Engine:
    """Returns a cached SQLAlchemy Engine bound to Turso or local SQLite3."""
    global _CACHED_ENGINE_KEY, _CACHED_ENGINE, _CACHED_SESSION_FACTORY
    cache_key = _build_engine_cache_key()
    with _ENGINE_LOCK:
        if _CACHED_ENGINE is not None and _CACHED_ENGINE_KEY == cache_key:
            return _CACHED_ENGINE

        if _CACHED_ENGINE is not None:
            _CACHED_ENGINE.dispose()

        if cache_key[0] == "turso":
            engine = create_engine(
                "sqlite://",
                creator=_create_sqlalchemy_turso_connection,
                pool_pre_ping=True,
                future=True,
            )
        else:
            engine = create_engine(
                cache_key[1],
                connect_args={"check_same_thread": False, "timeout": 30.0},
                future=True,
            )

        event.listen(engine, "connect", _apply_sqlite_pragmas)
        _CACHED_ENGINE = engine
        _CACHED_ENGINE_KEY = cache_key
        _CACHED_SESSION_FACTORY = sessionmaker(
            bind=engine,
            autocommit=False,
            autoflush=False,
            expire_on_commit=False,
            future=True,
        )
        return _CACHED_ENGINE


def get_session_factory() -> sessionmaker[Session]:
    """Returns the SQLAlchemy sessionmaker bound to the active Engine."""
    get_sqlalchemy_engine()
    assert _CACHED_SESSION_FACTORY is not None
    return _CACHED_SESSION_FACTORY


def reset_sqlalchemy_engine() -> None:
    """Disposes active SQLAlchemy engine pools cleanly."""
    global _CACHED_ENGINE_KEY, _CACHED_ENGINE, _CACHED_SESSION_FACTORY
    with _ENGINE_LOCK:
        if _CACHED_ENGINE is not None:
            _CACHED_ENGINE.dispose()
        _CACHED_ENGINE = None
        _CACHED_ENGINE_KEY = None
        _CACHED_SESSION_FACTORY = None


def close_database_connections() -> None:
    """Releases database engine pools gracefully during application shutdown."""
    reset_sqlalchemy_engine()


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
            message=f"SQLAlchemy database operation failed: {exc}",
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


@contextmanager
def db_transaction() -> Generator[sqlite3.Connection | _LibSQLConnectionProxy, None, None]:
    """Context manager providing an atomic transaction against Turso or SQLite3 with rollback on errors."""
    conn = create_db_connection(use_row_factory=True)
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
            message=f"Database operation failed: {exc}",
        ) from exc
    except DatabaseException:
        conn.rollback()
        raise
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_db() -> Generator[sqlite3.Connection | _LibSQLConnectionProxy, None, None]:
    """FastAPI dependency yielding a transactional database connection."""
    with db_transaction() as conn:
        yield conn


def _init_turso_schema_safely() -> None:
    """
    Validates existing Turso tables and applies only safe, explicit, non-destructive
    migrations without dropping or recreating existing tables or records.
    """
    conn = create_db_connection(use_row_factory=True)
    try:
        existing_rows = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%';"
        ).fetchall()
        existing_tables = {str(row["name"]) for row in existing_rows}
        missing_tables = [t for t in REQUIRED_TABLES if t not in existing_tables]

        if missing_tables:
            if not SCHEMA_PATH.exists():
                raise DatabaseException(
                    f"Turso schema incomplete (missing: {', '.join(missing_tables)}) and schema.sql not found at {SCHEMA_PATH}"
                )
            schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
            conn.executescript(schema_sql)

        # Explicit non-destructive column check on Products
        prod_cols = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(Products);").fetchall()
        }
        if prod_cols and "description" not in prod_cols:
            conn.execute(
                "ALTER TABLE Products ADD COLUMN description TEXT NOT NULL DEFAULT '';"
            )
        if prod_cols and "unit" not in prod_cols:
            conn.execute(
                "ALTER TABLE Products ADD COLUMN unit TEXT NOT NULL DEFAULT 'Units';"
            )

        conn.commit()

        after_rows = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%';"
        ).fetchall()
        after_tables = {str(row["name"]) for row in after_rows}
        still_missing = [t for t in REQUIRED_TABLES if t not in after_tables]
        if still_missing:
            raise DatabaseException(
                f"Turso database is missing required tables: {', '.join(still_missing)}"
            )
    except DatabaseException:
        conn.rollback()
        raise
    except sqlite3.Error as exc:
        conn.rollback()
        raise DatabaseException(f"Failed to validate Turso database schema: {exc}") from exc
    finally:
        conn.close()


def init_db() -> None:
    """Initializes/validates all 16 tables idempotently for Turso or local SQLite3 without overwriting existing records."""
    backend = get_database_backend()
    import models  # noqa: F401  # Registers all 16 ORM models on Base.metadata

    if backend == "turso":
        _init_turso_schema_safely()
        logger.info(
            "Database initialized backend=%s host=%s",
            backend,
            get_database_host(),
        )
        return

    if not SCHEMA_PATH.exists():
        raise DatabaseException(f"Database schema file not found at {SCHEMA_PATH}")

    schema_sql = SCHEMA_PATH.read_text(encoding="utf-8")
    conn = create_db_connection(use_row_factory=True)
    try:
        conn.executescript(schema_sql)
        prod_cols = {
            str(row["name"])
            for row in conn.execute("PRAGMA table_info(Products);").fetchall()
        }
        if "description" not in prod_cols:
            conn.execute(
                "ALTER TABLE Products ADD COLUMN description TEXT NOT NULL DEFAULT '';"
            )
        if "unit" not in prod_cols:
            conn.execute(
                "ALTER TABLE Products ADD COLUMN unit TEXT NOT NULL DEFAULT 'Units';"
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

    logger.info(
        "Database initialized backend=%s host=%s",
        backend,
        get_database_host(),
    )


def list_database_tables() -> list[str]:
    """Returns all user table names present in the active database."""
    conn = create_db_connection(use_row_factory=True)
    try:
        rows = conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%' "
            "ORDER BY name;"
        ).fetchall()
        return [str(row["name"]) for row in rows]
    finally:
        conn.close()


def get_database_status() -> dict[str, Any]:
    """Returns non-sensitive connection and schema readiness details for the active database."""
    try:
        backend = get_database_backend()
    except DatabaseException as exc:
        return {
            "backend": "unconfigured",
            "host": "unconfigured",
            "connected": False,
            "tables_count": 0,
            "missing_tables": list(REQUIRED_TABLES),
            "error": exc.message,
        }

    host = get_database_host()
    try:
        engine = get_sqlalchemy_engine()
        with engine.connect() as sa_conn:
            sa_conn.execute(text("SELECT 1;"))
        tables = set(list_database_tables())
        missing = [t for t in REQUIRED_TABLES if t not in tables]
        return {
            "backend": backend,
            "host": host,
            "connected": len(missing) == 0,
            "tables_count": len(tables),
            "missing_tables": missing,
            "error": None if not missing else f"Missing tables: {', '.join(missing)}",
        }
    except (SQLAlchemyError, sqlite3.Error, DatabaseException) as exc:
        return {
            "backend": backend,
            "host": host,
            "connected": False,
            "tables_count": 0,
            "missing_tables": list(REQUIRED_TABLES),
            "error": str(exc),
        }


def check_database_health() -> bool:
    """Verifies active database connectivity (Turso or local SQLite3) and required schema presence."""
    status = get_database_status()
    return bool(status["connected"])


def export_database_to_sqlite(target: Path) -> Path:
    """
    Exports a consistent, valid SQLite3 snapshot (.db) from either local SQLite3
    or remote Turso (strictly read-only on Turso, never altering production rows).
    """
    backend = get_database_backend()
    resolved_target = target.resolve()
    resolved_target.parent.mkdir(parents=True, exist_ok=True)

    if backend == "sqlite":
        src_path = get_sqlite_db_path()
        if not src_path.exists():
            init_db()
        src_conn = create_db_connection(use_row_factory=True)
        dst_conn = sqlite3.connect(str(resolved_target), timeout=30.0)
        try:
            assert isinstance(src_conn, sqlite3.Connection)
            src_conn.backup(dst_conn)
            dst_conn.commit()
        except sqlite3.Error as exc:
            raise DatabaseException(f"Failed to create SQLite3 database backup: {exc}") from exc
        finally:
            dst_conn.close()
            src_conn.close()
        return resolved_target

    # Remote Turso export: read DDL and row data safely into a local SQLite file
    src_conn = create_db_connection(use_row_factory=False)
    if resolved_target.exists():
        resolved_target.unlink()
    dst_conn = sqlite3.connect(str(resolved_target), timeout=30.0)
    try:
        schema_rows = src_conn.execute(
            """
            SELECT type, name, sql
            FROM sqlite_master
            WHERE sql IS NOT NULL
              AND name NOT LIKE 'sqlite_%'
            ORDER BY CASE type
                WHEN 'table' THEN 1
                WHEN 'index' THEN 2
                WHEN 'trigger' THEN 3
                ELSE 4
            END, name;
            """
        ).fetchall()

        table_ddls: list[tuple[str, str]] = []
        secondary_ddls: list[str] = []
        for obj_type, name, ddl in schema_rows:
            if obj_type == "table":
                table_ddls.append((str(name), str(ddl)))
            else:
                secondary_ddls.append(str(ddl))

        dst_conn.execute("PRAGMA foreign_keys = OFF;")
        for _tname, ddl in table_ddls:
            dst_conn.execute(ddl)

        for tname, _ddl in table_ddls:
            qt = _quote_identifier(tname)
            cur = src_conn.execute(f"SELECT * FROM {qt};")
            col_names = [str(col[0]) for col in (cur.description or ())]
            if not col_names:
                continue
            qcols = ", ".join(_quote_identifier(c) for c in col_names)
            placeholders = ", ".join("?" for _ in col_names)
            insert_sql = f"INSERT INTO {qt} ({qcols}) VALUES ({placeholders});"
            while True:
                batch = cur.fetchmany(500)
                if not batch:
                    break
                dst_conn.executemany(insert_sql, batch)

        # Preserve sqlite_sequence AUTOINCREMENT counters if present
        has_seq = src_conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence';"
        ).fetchone()
        if has_seq:
            seq_rows = src_conn.execute("SELECT name, seq FROM sqlite_sequence;").fetchall()
            if seq_rows:
                dst_has_seq = dst_conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sqlite_sequence';"
                ).fetchone()
                if dst_has_seq:
                    dst_conn.execute("DELETE FROM sqlite_sequence;")
                    dst_conn.executemany(
                        "INSERT INTO sqlite_sequence (name, seq) VALUES (?, ?);",
                        seq_rows,
                    )

        for ddl in secondary_ddls:
            dst_conn.execute(ddl)

        dst_conn.commit()
        integrity = dst_conn.execute("PRAGMA integrity_check;").fetchone()[0]
        if integrity != "ok":
            raise DatabaseException(f"Exported SQLite backup failed integrity check: {integrity}")
        dst_conn.execute("PRAGMA foreign_keys = ON;")
        return resolved_target
    except DatabaseException:
        raise
    except sqlite3.Error as exc:
        raise DatabaseException(f"Failed to export Turso database backup: {exc}") from exc
    finally:
        dst_conn.close()
        src_conn.close()


def create_database_backup(destination_path: Path | None = None) -> dict[str, Any]:
    """
    Creates a transactionally consistent SQLite3 backup file from the active database
    (works for both local SQLite3 and remote Turso).
    """
    backend = get_database_backend()
    if destination_path is None:
        if backend == "turso":
            backups_dir = (PROJECT_ROOT / "database" / "backups").resolve()
            source_name = "smartshelf-turso"
        else:
            source_path = get_sqlite_db_path()
            backups_dir = source_path.parent / "backups"
            source_name = source_path.name
        backups_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        target = (backups_dir / f"smartshelf_backup_{stamp}.db").resolve()
    else:
        source_name = "smartshelf-turso" if backend == "turso" else get_sqlite_db_path().name
        target = destination_path.resolve()
        target.parent.mkdir(parents=True, exist_ok=True)

    exported = export_database_to_sqlite(target)
    return {
        "status": "backed_up",
        "backend": backend,
        "source_database": source_name,
        "backup_file": str(exported),
        "backup_filename": exported.name,
        "size_bytes": exported.stat().st_size,
        "created_at": datetime.now(timezone.utc).isoformat(),
    }


def restore_database_from_sqlite(source_sqlite_path: Path) -> dict[str, Any]:
    """
    Safely restores a verified SQLite backup into an empty target database
    (local SQLite or remote Turso). Refuses to overwrite non-empty tables.
    """
    backend = get_database_backend()
    source = sqlite3.connect(str(source_sqlite_path), timeout=30.0)
    try:
        integrity = source.execute("PRAGMA integrity_check;").fetchone()[0]
        if integrity != "ok":
            raise DatabaseException("Uploaded database integrity check failed.")

        source_tables = {
            row[0]
            for row in source.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%';"
            ).fetchall()
        }
        if not set(REQUIRED_TABLES).issubset(source_tables):
            raise DatabaseException("Uploaded database schema is incomplete.")

        if backend == "sqlite":
            db_path = get_sqlite_db_path()
            destination = sqlite3.connect(str(db_path), timeout=30.0)
            try:
                target_tables = destination.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%';"
                ).fetchall()
                for (table_name,) in target_tables:
                    cnt = destination.execute(
                        f"SELECT COUNT(*) FROM {_quote_identifier(table_name)};"
                    ).fetchone()[0]
                    if cnt > 0:
                        raise ConflictException("Target database contains records. Restore cancelled.")

                source.backup(destination)
                destination.commit()
                dest_integrity = destination.execute("PRAGMA integrity_check;").fetchone()[0]
                if dest_integrity != "ok":
                    raise DatabaseException("Restored database integrity check failed.")
                return {
                    "success": True,
                    "message": "Database restored successfully",
                    "integrity": dest_integrity,
                    "products": destination.execute("SELECT COUNT(*) FROM Products;").fetchone()[0],
                    "alerts": destination.execute("SELECT COUNT(*) FROM Alerts;").fetchone()[0],
                    "inventory_summaries": destination.execute(
                        "SELECT COUNT(*) FROM Daily_Inventory_Summaries;"
                    ).fetchone()[0],
                    "users": destination.execute("SELECT COUNT(*) FROM Users;").fetchone()[0],
                }
            finally:
                destination.close()

        # Turso restore into empty Turso database
        init_db()
        with db_transaction() as dst:
            for table_name in list_database_tables():
                cnt = dst.execute(
                    f"SELECT COUNT(*) AS cnt FROM {_quote_identifier(table_name)};"
                ).fetchone()["cnt"]
                if int(cnt) > 0:
                    raise ConflictException("Target database contains records. Restore cancelled.")

            dst.execute("PRAGMA foreign_keys = OFF;")
            for table_name in TABLE_RESTORE_ORDER:
                qt = _quote_identifier(table_name)
                cur = source.execute(f"SELECT * FROM {qt};")
                cols = [str(col[0]) for col in (cur.description or ())]
                if not cols:
                    continue
                rows = cur.fetchall()
                if not rows:
                    continue
                qcols = ", ".join(_quote_identifier(c) for c in cols)
                placeholders = ", ".join("?" for _ in cols)
                dst.executemany(f"INSERT INTO {qt} ({qcols}) VALUES ({placeholders});", rows)

            dst.execute("PRAGMA foreign_keys = ON;")
            return {
                "success": True,
                "message": "Database restored successfully",
                "integrity": "ok",
                "products": int(dst.execute("SELECT COUNT(*) AS cnt FROM Products;").fetchone()["cnt"]),
                "alerts": int(dst.execute("SELECT COUNT(*) AS cnt FROM Alerts;").fetchone()["cnt"]),
                "inventory_summaries": int(
                    dst.execute("SELECT COUNT(*) AS cnt FROM Daily_Inventory_Summaries;").fetchone()["cnt"]
                ),
                "users": int(dst.execute("SELECT COUNT(*) AS cnt FROM Users;").fetchone()["cnt"]),
            }
    finally:
        source.close()
