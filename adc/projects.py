"""المشاريع المحفوظة: كل مستخدم بيحفظ ملفه ويرجع يفتحه تاني.

الملف الأصلي هو اللي بيتخزن (مضغوط)، مش نتيجة التحليل، عشان لما المستخدم يفتح المشروع
التحليل يتعاد من نفس الملف بنفس الكود، والأرقام تطلع زي ما كانت بالظبط.
"""

from __future__ import annotations

import json
import zlib
from dataclasses import dataclass, field

from . import db

FREE_MAX_PROJECTS = 25
MAX_PAYLOAD_BYTES = 25 * 1024 * 1024
MAX_NAME = 80


class ProjectError(Exception):
    def __init__(self, code: str, lang: str = "ar") -> None:
        super().__init__(code)
        self.code = code
        self.lang = lang

    @property
    def message(self) -> str:
        messages = {
            "ar": {
                "limit": f"الخطة المجانية بتسمح بـ{FREE_MAX_PROJECTS} مشروع. امسح مشروع قديم الأول.",
                "too_big": "الملف أكبر من 25 ميجا، مش هينفع يتحفظ. ارفعه من جديد في جلسة جديدة.",
                "empty": "مفيش ملف اتحفظ.",
                "missing": "المشروع مش موجود أو مش بتاعك.",
                "no_name": "اكتب اسم للمشروع.",
                "storage_down": "التخزين على السيرفر مش متاح دلوقتي، فالحفظ واقف.",
            },
            "en": {
                "limit": f"The free plan keeps {FREE_MAX_PROJECTS} projects. Delete an older one first.",
                "too_big": "This file is over 25 MB, too big to save. Re-upload it in a new session.",
                "empty": "There is no file to save.",
                "missing": "That project does not exist or is not yours.",
                "no_name": "Give the project a name.",
                "storage_down": "Server storage is unavailable right now, so saving is paused.",
            },
        }
        table = messages.get(self.lang, messages["ar"])
        return table.get(self.code, table["missing"])


@dataclass
class Project:
    id: str
    name: str
    filename: str
    sheet: str | None
    created_at: str
    meta: dict = field(default_factory=dict)
    size_bytes: int = 0


def _row_to_project(row) -> Project:
    try:
        meta = json.loads(row["meta"])
    except Exception:
        meta = {}
    return Project(
        id=row["id"],
        name=row["name"],
        filename=row["filename"],
        sheet=row["sheet"],
        created_at=row["created_at"],
        meta=meta if isinstance(meta, dict) else {},
        size_bytes=len(row["payload"] or b""),
    )


def count_for(user_id: str) -> int:
    if not db.available():
        return 0
    conn = db.connect()
    try:
        return int(conn.execute("SELECT COUNT(*) FROM projects WHERE user_id = ?", (user_id,)).fetchone()[0])
    finally:
        conn.close()


def save(user_id: str, name: str, raw: bytes, filename: str, sheet: str | None, meta: dict | None = None,
         lang: str = "ar") -> Project:
    if not db.available():
        raise ProjectError("storage_down", lang)
    if not raw:
        raise ProjectError("empty", lang)
    if len(raw) > MAX_PAYLOAD_BYTES:
        raise ProjectError("too_big", lang)
    clean_name = (name or "").strip()[:MAX_NAME] or (filename or "").strip()[:MAX_NAME]
    if not clean_name:
        raise ProjectError("no_name", lang)
    if count_for(user_id) >= FREE_MAX_PROJECTS:
        raise ProjectError("limit", lang)

    project_id = "prj_" + db.now().replace("-", "").replace(":", "") + "_" + str(count_for(user_id))
    packed = zlib.compress(raw, 6)
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO projects (id, user_id, name, filename, sheet, meta, payload, created_at) VALUES (?,?,?,?,?,?,?,?)",
            (
                project_id,
                user_id,
                clean_name,
                filename or "",
                sheet,
                json.dumps(meta or {}, ensure_ascii=False),
                packed,
                db.now(),
            ),
        )
        conn.execute(
            "INSERT INTO events (user_id, kind, detail, created_at) VALUES (?,?,?,?)",
            (user_id, "project_saved", clean_name, db.now()),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    finally:
        conn.close()
    return _row_to_project(row)


def list_for(user_id: str, limit: int = 100) -> list[Project]:
    if not db.available():
        return []
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT * FROM projects WHERE user_id = ? ORDER BY created_at DESC LIMIT ?",
            (user_id, limit),
        ).fetchall()
    finally:
        conn.close()
    return [_row_to_project(row) for row in rows]


def open_payload(user_id: str, project_id: str, lang: str = "ar") -> tuple[Project, bytes]:
    if not db.available():
        raise ProjectError("storage_down", lang)
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT * FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id)
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise ProjectError("missing", lang)
    raw = zlib.decompress(bytes(row["payload"]))
    return _row_to_project(row), raw


def delete(user_id: str, project_id: str) -> bool:
    if not db.available():
        return False
    conn = db.connect()
    try:
        cur = conn.execute("DELETE FROM projects WHERE id = ? AND user_id = ?", (project_id, user_id))
        conn.execute(
            "INSERT INTO events (user_id, kind, detail, created_at) VALUES (?,?,?,?)",
            (user_id, "project_deleted", project_id, db.now()),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
