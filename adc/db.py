"""طبقة التخزين: SQLite محليًا، وPostgres لما يكون فيه DATABASE_URL.

الترتيب: لو فيه متغير بيئة DATABASE_URL (أو ADC_DATABASE_URL)، أو سر في Streamlit
باسم DATABASE_URL، بنستخدم Postgres. غير كده SQLite في فولدر مؤقت.

الواجهة اللي باقي الكود بيشوفها واحدة في الحالتين: connect() بيرجع اتصال فيه
execute(sql, params) و commit() و close()، والصفوف بتتقرا بالاسم: row["email"].
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

_SQLITE_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL DEFAULT '',
    pass_hash   TEXT NOT NULL,
    salt        TEXT NOT NULL,
    plan        TEXT NOT NULL DEFAULT 'free',
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token       TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS organizations (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    brand_name  TEXT,
    accent      TEXT,
    logo        TEXT,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
    org_id      TEXT NOT NULL,
    user_id     TEXT NOT NULL,
    role        TEXT NOT NULL DEFAULT 'member',
    created_at  TEXT NOT NULL,
    PRIMARY KEY (org_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_memberships_user ON memberships(user_id);
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    filename    TEXT NOT NULL,
    sheet       TEXT,
    meta        TEXT NOT NULL DEFAULT '{}',
    org_id      TEXT,
    payload     BLOB NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id, created_at DESC);
CREATE TABLE IF NOT EXISTS events (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id     TEXT,
    kind        TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
"""

_POSTGRES_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          TEXT PRIMARY KEY,
    email       TEXT NOT NULL UNIQUE,
    name        TEXT NOT NULL DEFAULT '',
    pass_hash   TEXT NOT NULL,
    salt        TEXT NOT NULL,
    plan        TEXT NOT NULL DEFAULT 'free',
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token       TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at  TEXT NOT NULL,
    expires_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS organizations (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    brand_name  TEXT,
    accent      TEXT,
    logo        TEXT,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS memberships (
    org_id      TEXT NOT NULL,
    user_id     TEXT NOT NULL,
    role        TEXT NOT NULL DEFAULT 'member',
    created_at  TEXT NOT NULL,
    PRIMARY KEY (org_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_memberships_user ON memberships(user_id);
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    filename    TEXT NOT NULL,
    sheet       TEXT,
    meta        TEXT NOT NULL DEFAULT '{}',
    org_id      TEXT,
    payload     BYTEA NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id, created_at DESC);
CREATE TABLE IF NOT EXISTS events (
    id          BIGSERIAL PRIMARY KEY,
    user_id     TEXT,
    kind        TEXT NOT NULL,
    detail      TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL
);
"""

_lock = threading.Lock()
_ready = False
_error = ""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def database_url() -> str:
    url = (os.environ.get("DATABASE_URL") or os.environ.get("ADC_DATABASE_URL") or "").strip()
    if url:
        return url
    try:
        import streamlit as st

        return str(st.secrets.get("DATABASE_URL", "") or "").strip()
    except Exception:
        return ""


def backend() -> str:
    return "postgres" if database_url() else "sqlite"


def durable() -> bool:
    """هل التخزين بيفضل بعد إعادة تشغيل السيرفر؟"""
    return backend() == "postgres"


def data_dir() -> Path:
    raw = os.environ.get("ADC_DATA_DIR") or os.path.join(tempfile.gettempdir(), "adc-data")
    return Path(raw)


def db_file() -> Path:
    return data_dir() / "adc.sqlite3"


class Row(dict):
    """صف بيتقرا بالاسم أو بالترتيب، زي sqlite3.Row."""

    def __getitem__(self, key):
        if isinstance(key, int):
            return list(self.values())[key]
        return dict.__getitem__(self, key)


class _PgCursor:
    def __init__(self, cursor):
        self._cursor = cursor

    def _row(self, values):
        if values is None:
            return None
        names = [column[0] for column in (self._cursor.description or [])]
        return Row(zip(names, values))

    def fetchone(self):
        return self._row(self._cursor.fetchone())

    def fetchall(self):
        return [self._row(values) for values in self._cursor.fetchall()]

    @property
    def rowcount(self):
        return self._cursor.rowcount


class _PgConnection:
    """غلاف صغير حوالين pg8000 بنفس واجهة sqlite3.Connection اللي الكود بيستخدمها."""

    def __init__(self, url: str) -> None:
        import ssl

        self._url = url
        self._cached = False

        import pg8000.dbapi as pg

        parts = urlparse(url)
        query = parse_qs(parts.query)
        sslmode = (query.get("sslmode", ["prefer"])[0] or "prefer").lower()
        context = None
        if sslmode != "disable":
            context = ssl.create_default_context()
            if sslmode in ("require", "prefer", "allow"):
                context.check_hostname = False
                context.verify_mode = ssl.CERT_NONE
        self._conn = pg.connect(
            user=unquote(parts.username or "postgres"),
            password=unquote(parts.password or ""),
            host=parts.hostname or "127.0.0.1",
            port=parts.port or 5432,
            database=(parts.path or "/postgres").lstrip("/") or "postgres",
            ssl_context=context,
            timeout=15,
        )

    def execute(self, sql: str, params=()):
        try:
            cursor = self._conn.cursor()
            cursor.execute(sql.replace("?", "%s"), tuple(params or ()))
            return _PgCursor(cursor)
        except Exception:
            if not self._cached:
                raise
            # الاتصال المشترك وقع: نعمل واحد جديد ونجرب تاني
            self._conn = _new_pg(self._url)._conn
            cursor = self._conn.cursor()
            cursor.execute(sql.replace("?", "%s"), tuple(params or ()))
            return _PgCursor(cursor)

    def executescript(self, script: str) -> None:
        cursor = self._conn.cursor()
        for statement in script.split(";"):
            if statement.strip():
                cursor.execute(statement)

    def commit(self) -> None:
        self._conn.commit()

    def close(self) -> None:
        if self._cached:  # اتصال مشترك: منقفلوش، بس نثبّت الشغل
            try:
                self._conn.commit()
            except Exception:
                pass
            return
        self._conn.close()


_local = threading.local()


def _new_pg(url: str) -> "_PgConnection":
    return _PgConnection(url)


def _cached_pg(url: str) -> "_PgConnection":
    """اتصال واحد لكل ثريد: فتح اتصال TLS جديد لكل عملية كان بياخد ثواني."""
    cache = getattr(_local, "conns", None)
    if cache is None:
        cache = {}
        _local.conns = cache
    conn = cache.get(url)
    if conn is None:
        conn = _new_pg(url)
        conn._cached = True
        cache[url] = conn
    return conn


def _migrate(conn, postgres: bool) -> None:
    """ترقية قاعدة قديمة: عمود org_id في المشاريع (الشركات اتضافت بعد أول نسخة)."""
    try:
        if postgres:
            rows = conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'projects'"
            ).fetchall()
            columns = [row[0] for row in rows]
        else:
            columns = [row[1] for row in conn.execute("PRAGMA table_info(projects)").fetchall()]
        if "org_id" not in columns:
            conn.execute("ALTER TABLE projects ADD COLUMN org_id TEXT")
            conn.commit()
        if postgres:
            org_rows = conn.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'organizations'"
            ).fetchall()
            org_columns = [row[0] for row in org_rows]
        else:
            org_columns = [row[1] for row in conn.execute("PRAGMA table_info(organizations)").fetchall()]
        for column in ("brand_name", "accent", "logo"):
            if column not in org_columns:
                conn.execute(f"ALTER TABLE organizations ADD COLUMN {column} TEXT")
                conn.commit()
    except Exception:
        pass


def init() -> str | None:
    """ينشئ الجداول لو مش موجودة. بيرجع رسالة الخطأ أو None لو تمام."""
    global _ready, _error
    if _ready:
        return None
    with _lock:
        if _ready:
            return None
        try:
            url = database_url()
            if url:
                conn = _PgConnection(url)
                try:
                    conn.executescript(_POSTGRES_SCHEMA)
                    _migrate(conn, postgres=True)
                    conn.execute("SELECT 1 FROM users LIMIT 1")
                    conn.commit()
                finally:
                    conn.close()
            else:
                directory = data_dir()
                directory.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(db_file(), timeout=10)
                try:
                    conn.execute("PRAGMA journal_mode=WAL")
                    conn.executescript(_SQLITE_SCHEMA)
                    _migrate(conn, postgres=False)
                    conn.commit()
                finally:
                    conn.close()
            _ready = True
            _error = ""
            return None
        except Exception as error:  # شبكة مقطوعة، كلمة سر غلط، أو قرص للقراءة فقط
            _error = f"{type(error).__name__}: {error}"
            return _error


def available() -> bool:
    return init() is None


def last_error() -> str:
    return _error


def connect():
    error = init()
    if error:
        raise RuntimeError(error)
    url = database_url()
    if url:
        return _cached_pg(url)
    conn = sqlite3.connect(db_file(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn
