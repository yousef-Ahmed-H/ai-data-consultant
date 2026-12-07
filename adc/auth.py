"""حسابات المستخدمين: إنشاء حساب، دخول، جلسات.

الباسورد بيتخزن كـ PBKDF2-SHA256 مع ملح لكل مستخدم، ومفيش أي نص صريح في قاعدة البيانات.
الجلسة توكن عشوائي بيتخزن في قاعدة البيانات وبيوصل للمتصفح عن طريق كوكي.
"""

from __future__ import annotations

import hashlib
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from . import db

ROUNDS = 210_000
MIN_PASSWORD = 8
MAX_PASSWORD = 200
SESSION_DAYS = 30
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$")

MESSAGES = {
    "ar": {
        "bad_email": "الإيميل مش شكله صح. اكتبه زي name@example.com.",
        "short_password": "الباسورد لازم 8 حروف أو أرقام على الأقل.",
        "long_password": "الباسورد طويل أوي.",
        "email_taken": "الإيميل ده عليه حساب بالفعل. جرّب تدخل.",
        "bad_credentials": "الإيميل أو الباسورد مش مظبوط.",
        "storage_down": "التخزين على السيرفر مش متاح دلوقتي، فالحسابات واقفة. التحليل شغال عادي.",
        "name_required": "اكتب اسمك أو اسم الشركة.",
    },
    "en": {
        "bad_email": "That email does not look right. Use the name@example.com shape.",
        "short_password": "The password needs at least 8 characters.",
        "long_password": "That password is too long.",
        "email_taken": "An account already uses this email. Try signing in.",
        "bad_credentials": "Wrong email or password.",
        "storage_down": "Server storage is unavailable right now, so accounts are paused. Analysis still works.",
        "name_required": "Enter your name or your business name.",
    },
}


class AuthError(Exception):
    def __init__(self, code: str, lang: str = "ar") -> None:
        super().__init__(code)
        self.code = code
        self.lang = lang

    @property
    def message(self) -> str:
        table = MESSAGES.get(self.lang, MESSAGES["ar"])
        return table.get(self.code, table["bad_credentials"])


@dataclass
class User:
    id: str
    email: str
    name: str
    plan: str
    created_at: str


def _row_to_user(row) -> User:
    return User(id=row["id"], email=row["email"], name=row["name"], plan=row["plan"], created_at=row["created_at"])


def hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt.encode("utf-8"), ROUNDS).hex()


def new_id(prefix: str) -> str:
    return prefix + secrets.token_hex(9)


def signup(email: str, password: str, name: str = "", lang: str = "ar") -> User:
    if not db.available():
        raise AuthError("storage_down", lang)
    email = (email or "").strip().lower()
    name = (name or "").strip()
    if not EMAIL_RE.match(email):
        raise AuthError("bad_email", lang)
    if not name:
        raise AuthError("name_required", lang)
    if len(password or "") < MIN_PASSWORD:
        raise AuthError("short_password", lang)
    if len(password) > MAX_PASSWORD:
        raise AuthError("long_password", lang)

    salt = secrets.token_hex(16)
    user_id = new_id("usr_")
    conn = db.connect()
    try:
        exists = conn.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone()
        if exists:
            raise AuthError("email_taken", lang)
        conn.execute(
            "INSERT INTO users (id, email, name, pass_hash, salt, plan, created_at) VALUES (?,?,?,?,?,?,?)",
            (user_id, email, name, hash_password(password, salt), salt, "free", db.now()),
        )
        conn.execute(
            "INSERT INTO events (user_id, kind, detail, created_at) VALUES (?,?,?,?)",
            (user_id, "signup", email, db.now()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    finally:
        conn.close()
    return _row_to_user(row)


def login(email: str, password: str, lang: str = "ar") -> User:
    if not db.available():
        raise AuthError("storage_down", lang)
    email = (email or "").strip().lower()
    if not EMAIL_RE.match(email) or not password:
        raise AuthError("bad_credentials", lang)
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if row is None:
            raise AuthError("bad_credentials", lang)
        expected = row["pass_hash"]
        actual = hash_password(password, row["salt"])
        if not secrets.compare_digest(expected, actual):
            raise AuthError("bad_credentials", lang)
        conn.execute(
            "INSERT INTO events (user_id, kind, detail, created_at) VALUES (?,?,?,?)",
            (row["id"], "login", "", db.now()),
        )
        conn.commit()
        return _row_to_user(row)
    finally:
        conn.close()


def create_session(user_id: str) -> str:
    token = secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS)).isoformat(timespec="seconds")
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
            (token, user_id, db.now(), expires),
        )
        conn.execute("DELETE FROM sessions WHERE expires_at < ?", (db.now(),))
        conn.commit()
    finally:
        conn.close()
    return token


def user_for_token(token: str | None) -> User | None:
    if not token or not db.available():
        return None
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ? AND s.expires_at > ?",
            (token, db.now()),
        ).fetchone()
    finally:
        conn.close()
    return _row_to_user(row) if row else None


def drop_session(token: str | None) -> None:
    if not token or not db.available():
        return
    conn = db.connect()
    try:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
        conn.commit()
    finally:
        conn.close()


def change_password(user_id: str, old_password: str, new_password: str, lang: str = "ar") -> None:
    if len(new_password or "") < MIN_PASSWORD:
        raise AuthError("short_password", lang)
    conn = db.connect()
    try:
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None or not secrets.compare_digest(row["pass_hash"], hash_password(old_password, row["salt"])):
            raise AuthError("bad_credentials", lang)
        salt = secrets.token_hex(16)
        conn.execute(
            "UPDATE users SET pass_hash = ?, salt = ? WHERE id = ?",
            (hash_password(new_password, salt), salt, user_id),
        )
        conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
        conn.commit()
    finally:
        conn.close()
