"""Shared SQLite / PostgreSQL database boundary for Redline Rogues.

Explicitly routes `postgresql://` / `postgres://` to PostgreSQL (via psycopg 3)
and `sqlite://` / file paths to SQLite. Never silently falls back from
PostgreSQL to SQLite.
"""
import os
import sqlite3
from typing import Any, Iterable, Optional, Set, Tuple

try:
    import psycopg
    from psycopg.rows import dict_row
except ImportError:  # pragma: no cover - verified by fail-closed tests
    psycopg = None  # type: ignore
    dict_row = None  # type: ignore


def parse_database_target(target: Optional[str] = None) -> Tuple[str, str]:
    raw = (target if target is not None else os.getenv("DATABASE_URL", "sqlite:///./redline_rogues.db")).strip()
    if not raw:
        raise ValueError("DATABASE_URL must not be empty.")
    lower = raw.lower()
    if lower.startswith("postgresql://") or lower.startswith("postgres://"):
        return "postgres", raw
    if lower.startswith("sqlite:///"):
        return "sqlite", raw[len("sqlite:///"):]
    if lower.startswith("sqlite://"):
        return "sqlite", raw[len("sqlite://"):]
    if "://" in raw:
        raise ValueError(f"Unsupported DATABASE_URL scheme: {raw.split('://', 1)[0]}")
    return "sqlite", raw


def is_integrity_error(exc: BaseException) -> bool:
    if isinstance(exc, sqlite3.IntegrityError):
        return True
    if psycopg is not None and isinstance(exc, psycopg.IntegrityError):
        return True
    return False


def _translate_sql(sql: str, dialect: str) -> str:
    if dialect != "postgres":
        return sql
    # Translate positional '?' placeholders to '%s' outside single-quoted string literals.
    out = []
    in_quote = False
    i = 0
    n = len(sql)
    while i < n:
        ch = sql[i]
        if ch == "'":
            out.append(ch)
            if in_quote and i + 1 < n and sql[i + 1] == "'":
                out.append("'")
                i += 2
                continue
            in_quote = not in_quote
        elif ch == "?" and not in_quote:
            out.append("%s")
        else:
            out.append(ch)
        i += 1
    return "".join(out)


class CompatCursor:
    def __init__(self, raw_cursor: Any):
        self._cur = raw_cursor

    def fetchone(self):
        return self._cur.fetchone()

    def fetchall(self):
        return self._cur.fetchall()

    @property
    def rowcount(self) -> int:
        return self._cur.rowcount

    def close(self) -> None:
        self._cur.close()


class CompatConnection:
    def __init__(self, dialect: str, raw_conn: Any):
        self.dialect = dialect
        self._conn = raw_conn

    def execute(self, sql: str, params: Iterable[Any] = ()) -> CompatCursor:
        translated = _translate_sql(sql, self.dialect)
        if self.dialect == "sqlite":
            cur = self._conn.execute(translated, tuple(params))
            return CompatCursor(cur)
        cur = self._conn.cursor()
        cur.execute(translated, tuple(params))
        return CompatCursor(cur)

    def executemany(self, sql: str, seq_of_params: Iterable[Iterable[Any]]) -> None:
        translated = _translate_sql(sql, self.dialect)
        if self.dialect == "sqlite":
            self._conn.executemany(translated, seq_of_params)
            return
        cur = self._conn.cursor()
        try:
            cur.executemany(translated, seq_of_params)
        finally:
            cur.close()

    def begin_immediate(self) -> None:
        if self.dialect == "sqlite":
            self._conn.execute("BEGIN IMMEDIATE")
        else:
            cur = self._conn.cursor()
            try:
                cur.execute("BEGIN")
            finally:
                cur.close()

    def commit(self) -> None:
        self._conn.commit()

    def rollback(self) -> None:
        self._conn.rollback()

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "CompatConnection":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        try:
            if exc_type is None:
                self._conn.commit()
            else:
                self._conn.rollback()
        finally:
            self._conn.close()


def open_connection(target: Optional[str] = None, *, autocommit_sqlite: bool = False) -> CompatConnection:
    dialect, dsn_or_path = parse_database_target(target)
    if dialect == "sqlite":
        conn = sqlite3.connect(
            dsn_or_path,
            timeout=15.0,
            isolation_level=None if autocommit_sqlite else "",
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        conn.execute("PRAGMA busy_timeout=5000;")
        return CompatConnection("sqlite", conn)

    if psycopg is None:
        raise RuntimeError("PostgreSQL selected via DATABASE_URL, but psycopg is not installed.")
    try:
        conn = psycopg.connect(dsn_or_path, connect_timeout=5, autocommit=False, row_factory=dict_row)
        return CompatConnection("postgres", conn)
    except Exception as exc:
        raise RuntimeError(f"Failed to connect to PostgreSQL: {exc}") from exc


def get_table_columns(conn: CompatConnection, table_name: str) -> Set[str]:
    if conn.dialect == "sqlite":
        rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
        return {r["name"] for r in rows}
    rows = conn.execute(
        "SELECT column_name AS name FROM information_schema.columns WHERE table_schema='public' AND table_name=?",
        (table_name,),
    ).fetchall()
    return {r["name"] for r in rows}
