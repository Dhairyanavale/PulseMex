"""Database access for SQLite (local / offline / tests) and PostgreSQL (cloud, pooled).

Service code is written once, in portable SQL with `?` placeholders:
  * SQLite: used as-is.  PostgreSQL: `?` -> `%s` automatically.
  * `... FOR UPDATE` row locks are real on PostgreSQL and stripped on SQLite, where
    `BEGIN IMMEDIATE` already serialises writers.
  * PostgreSQL JSONB / TIMESTAMPTZ come back as text / ISO-8601 'Z' strings, so rows look identical
    on both engines (this is what keeps ledger hashes and record digests engine-independent).

Writes use db.tx() (one transaction, commit on success / rollback on error); reads use db.session().
`db.conn` / db.all() / db.one() are kept for backward compatibility with older code and tests.
"""
import os
import re
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

_FOR_UPDATE = re.compile(r"\s+FOR\s+UPDATE\b", re.I)


def adapt_sql(sql: str, dialect: str) -> str:
    if dialect == "sqlite":
        return _FOR_UPDATE.sub("", sql)
    return sql.replace("%", "%%").replace("?", "%s")


class Conn:
    """Thin dialect-aware wrapper around a raw DB-API connection."""

    def __init__(self, raw, dialect: str):
        self.raw, self.dialect = raw, dialect

    def execute(self, sql, params=()):
        return self.raw.execute(adapt_sql(sql, self.dialect), tuple(params))


class _Rows:
    """Result of an autocommit execute on the pool: already fetched, cursor-like."""

    def __init__(self, rows, rowcount):
        self._rows, self.rowcount = list(rows), rowcount

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)

    def __iter__(self):
        return iter(self._rows)


class _AutoConn:
    """PostgreSQL stand-in for the old `db.conn.execute(...)` (each call = its own transaction)."""

    def __init__(self, db):
        self._db = db

    def execute(self, sql, params=()):
        with self._db.tx() as c:
            cur = c.execute(sql, params)
            rows = cur.fetchall() if getattr(cur, "description", None) else []
            return _Rows(rows, cur.rowcount)


def _parse_target(target: str):
    if target.startswith(("postgres://", "postgresql://")):
        return "postgresql", target
    if target.startswith("sqlite:///"):
        return "sqlite", target[len("sqlite:///"):]
    return "sqlite", target


class Database:
    def __init__(self, target: str, *, pool_min: int = 1, pool_max: int = 10, connect_timeout: int = 10):
        self.dialect, self.target = _parse_target(target)
        self.lock = threading.RLock()
        if self.dialect == "sqlite":
            path = self.target
            if path != ":memory:":
                os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
            self._conn = sqlite3.connect(path, check_same_thread=False, isolation_level=None,
                                         timeout=max(connect_timeout, 5))
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA foreign_keys=ON")
            if path != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")   # several processes may share the file
                self._conn.execute("PRAGMA synchronous=NORMAL")
                self._conn.execute("PRAGMA busy_timeout=10000")
            self.pool = None
        else:
            try:
                from psycopg.rows import dict_row
                from psycopg_pool import ConnectionPool
            except ImportError as e:  # pragma: no cover
                raise RuntimeError("PostgreSQL needs: pip install 'psycopg[binary,pool]'") from e
            self.pool = ConnectionPool(self.target, min_size=pool_min, max_size=pool_max, open=True,
                                       timeout=connect_timeout, configure=_pg_configure,
                                       kwargs={"row_factory": dict_row})
            self.pool.wait(timeout=connect_timeout)

    # ---- transactions ----
    @contextmanager
    def tx(self):
        """Write transaction: commit on success, roll back on any error. Don't nest."""
        if self.dialect == "sqlite":
            with self.lock:
                self._conn.execute("BEGIN IMMEDIATE")
                try:
                    yield Conn(self._conn, "sqlite")
                    self._conn.execute("COMMIT")
                except BaseException:
                    self._conn.execute("ROLLBACK")
                    raise
        else:
            with self.pool.connection() as raw:      # psycopg_pool commits / rolls back on exit
                yield Conn(raw, "postgresql")

    @contextmanager
    def session(self):
        """Read access (no explicit transaction control needed)."""
        if self.dialect == "sqlite":
            with self.lock:
                yield Conn(self._conn, "sqlite")
        else:
            with self.pool.connection() as raw:
                yield Conn(raw, "postgresql")

    # ---- convenience / backward compatibility ----
    def all(self, sql, params=()):
        with self.session() as c:
            return c.execute(sql, params).fetchall()

    def one(self, sql, params=()):
        with self.session() as c:
            return c.execute(sql, params).fetchone()

    @property
    def conn(self):
        return Conn(self._conn, "sqlite") if self.dialect == "sqlite" else _AutoConn(self)

    def ping(self) -> bool:
        return self.one("SELECT 1 AS ok")["ok"] == 1

    def close(self):
        if getattr(self, "_closed", False):
            return
        self._closed = True
        if self.dialect == "sqlite":
            self._conn.close()
        else:
            self.pool.close()

    def __del__(self):              # Python 3.13+ warns about unclosed sqlite3 connections
        try:
            self.close()
        except Exception:
            pass


def _pg_configure(conn):  # pragma: no cover - needs a live PostgreSQL
    """Make PostgreSQL rows look like SQLite rows: JSON as text, timestamps as ISO-8601 'Z'."""
    from psycopg.adapt import Loader
    from psycopg.types.string import TextLoader

    class IsoTimestamptz(Loader):
        def load(self, data):
            s = bytes(data).decode()
            dt = datetime.fromisoformat(s.replace(" ", "T"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    conn.adapters.register_loader("jsonb", TextLoader)
    conn.adapters.register_loader("json", TextLoader)
    conn.adapters.register_loader("timestamptz", IsoTimestamptz)
    conn.execute("SET TIME ZONE 'UTC'")
    conn.commit()
