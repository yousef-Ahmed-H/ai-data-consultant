"""طبقة التخزين: SQLite محليًا، والواجهة نفسها تصلح لـ Postgres بعد كده.

مكان الملف: متغير البيئة ADC_DATA_DIR، والافتراضي فولدر مؤقت على السيرفر.
الفولدر المؤقت بيتمسح مع إعادة تشغيل السيرفر، وده مكتوب صريح في docs/architecture.md.
"""

from __future__ import annotations

import os
import sqlite3
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

_SCHEMA = """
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
CREATE TABLE IF NOT EXISTS projects (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    filename    TEXT NOT NULL,
    sheet       TEXT,
    meta        TEXT NOT NULL DEFAULT '{}',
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

_lock = threading.Lock()
_ready = False
_error = ""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def data_dir() -> Path:
    raw = os.environ.get("ADC_DATA_DIR") or os.path.join(tempfile.gettempdir(), "adc-data")
    return Path(raw)


def db_file() -> Path:
    return data_dir() / "adc.sqlite3"


def init() -> str | None:
    """ينشئ الجداول لو مش موجودة. بيرجع رسالة الخطأ أو None لو تمام."""
    global _ready, _error
    if _ready:
        return None
    with _lock:
        if _ready:
            return None
        try:
            directory = data_dir()
            directory.mkdir(parents=True, exist_ok=True)
            conn = sqlite3.connect(db_file(), timeout=10)
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(_SCHEMA)
                conn.commit()
            finally:
                conn.close()
            _ready = True
            _error = ""
            return None
        except Exception as error:  # قرص للقراءة فقط أو مساحة ممنوعة
            _error = f"{type(error).__name__}: {error}"
            return _error


def available() -> bool:
    return init() is None


def last_error() -> str:
    return _error


def connect() -> sqlite3.Connection:
    error = init()
    if error:
        raise RuntimeError(error)
    conn = sqlite3.connect(db_file(), timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn
