"""الشركات: كل شركة ليها أعضاء وأدوار، والبيانات معزولة بين الشركات.

الفكرة: المستخدم ملك شركة أو أكتر، وشغله (المشاريع) بيتخزن على الشركة مش على الفرد.
يعني لو شركة عندها 3 موظفين، كلهم بيشوفوا مشاريع الشركة، ومش شايفين أي حاجة عن شركة تانية.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass, field

from . import db

OWNER = "owner"
ADMIN = "admin"
MEMBER = "member"

ROLES = (OWNER, ADMIN, MEMBER)
FREE_MAX_MEMBERS = 3
MAX_ORG_NAME = 80

_CAN_MANAGE = (OWNER, ADMIN)


class OrgError(Exception):
    def __init__(self, code: str, lang: str = "ar") -> None:
        super().__init__(code)
        self.code = code
        self.lang = lang

    @property
    def message(self) -> str:
        messages = {
            "ar": {
                "no_name": "اكتب اسم الشركة.",
                "not_member": "انت مش عضو في الشركة دي.",
                "not_admin": "الصلاحية دي للأدمن أو صاحب الحساب بس.",
                "already_member": "الإيميل ده عضو في الشركة بالفعل.",
                "no_account": "مفيش حساب بالإيميل ده. اطلب منه يعمل حساب الأول، وبعدها ضيفه.",
                "limit": f"الخطة المجانية بتسمح بـ{FREE_MAX_MEMBERS} أعضاء للشركة.",
                "last_owner": "لازم يفضل صاحب حساب واحد على الأقل في الشركة.",
                "missing": "الشركة أو العضو مش موجود.",
                "storage_down": "التخزين مش متاح دلوقتي.",
            },
            "en": {
                "no_name": "Give the company a name.",
                "not_member": "You are not a member of this company.",
                "not_admin": "Only an admin or the owner can do that.",
                "already_member": "That email is already a member.",
                "no_account": "No account uses that email. Ask them to sign up first, then add them.",
                "limit": f"The free plan allows {FREE_MAX_MEMBERS} members per company.",
                "last_owner": "A company needs at least one owner.",
                "missing": "That company or member does not exist.",
                "storage_down": "Storage is unavailable right now.",
            },
        }
        table = messages.get(self.lang, messages["ar"])
        return table.get(self.code, table["missing"])


@dataclass
class Org:
    id: str
    name: str
    role: str = MEMBER
    created_at: str = ""
    members: int = 0
    brand_name: str = ""
    accent: str = ""
    logo: str = ""

    @property
    def display_name(self) -> str:
        """الاسم اللي العميل بيشوفه: اسم البراند لو الشركة حددته، وإلا اسم الشركة."""
        return self.brand_name or self.name


@dataclass
class Member:
    user_id: str
    email: str
    name: str
    role: str
    joined_at: str = ""
    extra: dict = field(default_factory=dict)


def _new_id() -> str:
    return "org_" + secrets.token_hex(8)


def can_manage(role: str) -> bool:
    return role in _CAN_MANAGE


def create(user_id: str, name: str, lang: str = "ar") -> Org:
    if not db.available():
        raise OrgError("storage_down", lang)
    clean = (name or "").strip()[:MAX_ORG_NAME]
    if not clean:
        raise OrgError("no_name", lang)
    org_id = _new_id()
    stamp = db.now()
    conn = db.connect()
    try:
        conn.execute(
            "INSERT INTO organizations (id, name, created_at) VALUES (?,?,?)",
            (org_id, clean, stamp),
        )
        conn.execute(
            "INSERT INTO memberships (org_id, user_id, role, created_at) VALUES (?,?,?,?)",
            (org_id, user_id, OWNER, stamp),
        )
        conn.execute(
            "INSERT INTO events (user_id, kind, detail, created_at) VALUES (?,?,?,?)",
            (user_id, "org_created", clean, stamp),
        )
        conn.commit()
    finally:
        conn.close()
    return Org(id=org_id, name=clean, role=OWNER, created_at=stamp, members=1)


def for_user(user_id: str) -> list[Org]:
    """كل الشركات اللي المستخدم عضو فيها، وبيعته الأول."""
    if not db.available():
        return []
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT o.id, o.name, o.created_at, o.brand_name, o.accent, o.logo, m.role,"
            " (SELECT COUNT(*) FROM memberships mm WHERE mm.org_id = o.id) AS members"
            " FROM memberships m JOIN organizations o ON o.id = m.org_id"
            " WHERE m.user_id = ? ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'admin' THEN 1 ELSE 2 END,"
            " o.created_at ASC",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return [
        Org(id=row["id"], name=row["name"], role=row["role"], created_at=row["created_at"],
            members=int(row["members"]), brand_name=row["brand_name"] or "",
            accent=row["accent"] or "", logo=row["logo"] or "")
        for row in rows
    ]


def role_of(org_id: str, user_id: str) -> str | None:
    if not db.available() or not org_id or not user_id:
        return None
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT role FROM memberships WHERE org_id = ? AND user_id = ?", (org_id, user_id)
        ).fetchone()
    finally:
        conn.close()
    return row["role"] if row else None


def get(org_id: str) -> Org | None:
    if not db.available() or not org_id:
        return None
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, name, brand_name, accent, logo, created_at FROM organizations WHERE id = ?",
            (org_id,),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        return None
    return Org(id=row["id"], name=row["name"], created_at=row["created_at"],
               brand_name=row["brand_name"] or "", accent=row["accent"] or "", logo=row["logo"] or "")


def members(org_id: str) -> list[Member]:
    if not db.available():
        return []
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT m.user_id, m.role, m.created_at, u.email, u.name"
            " FROM memberships m JOIN users u ON u.id = m.user_id"
            " WHERE m.org_id = ? ORDER BY m.created_at ASC",
            (org_id,),
        ).fetchall()
    finally:
        conn.close()
    return [
        Member(user_id=row["user_id"], email=row["email"], name=row["name"],
               role=row["role"], joined_at=row["created_at"])
        for row in rows
    ]


def add_member(org_id: str, actor_id: str, email: str, role: str = MEMBER, lang: str = "ar") -> Member:
    """إضافة عضو بالإيميل. لازم الحساب يكون موجود، ومحدش يقدر يضيف نفسه أكتر من مرة."""
    if not db.available():
        raise OrgError("storage_down", lang)
    actor_role = role_of(org_id, actor_id)
    if actor_role is None:
        raise OrgError("not_member", lang)
    if not can_manage(actor_role):
        raise OrgError("not_admin", lang)
    clean_email = (email or "").strip().lower()
    conn = db.connect()
    try:
        user = conn.execute("SELECT id, email, name FROM users WHERE email = ?", (clean_email,)).fetchone()
        if user is None:
            raise OrgError("no_account", lang)
        existing = conn.execute(
            "SELECT role FROM memberships WHERE org_id = ? AND user_id = ?", (org_id, user["id"])
        ).fetchone()
        if existing:
            raise OrgError("already_member", lang)
        total = conn.execute(
            "SELECT COUNT(*) FROM memberships WHERE org_id = ?", (org_id,)
        ).fetchone()[0]
        if int(total) >= FREE_MAX_MEMBERS:
            raise OrgError("limit", lang)
        if role not in ROLES or role == OWNER:
            role = MEMBER
        conn.execute(
            "INSERT INTO memberships (org_id, user_id, role, created_at) VALUES (?,?,?,?)",
            (org_id, user["id"], role, db.now()),
        )
        conn.execute(
            "INSERT INTO events (user_id, kind, detail, created_at) VALUES (?,?,?,?)",
            (actor_id, "member_added", f"{clean_email}:{role}", db.now()),
        )
        conn.commit()
        return Member(user_id=user["id"], email=user["email"], name=user["name"], role=role)
    finally:
        conn.close()


def remove_member(org_id: str, actor_id: str, user_id: str, lang: str = "ar") -> bool:
    if not db.available():
        return False
    actor_role = role_of(org_id, actor_id)
    if actor_role is None:
        raise OrgError("not_member", lang)
    if not can_manage(actor_role) and actor_id != user_id:
        raise OrgError("not_admin", lang)
    conn = db.connect()
    try:
        target_role = conn.execute(
            "SELECT role FROM memberships WHERE org_id = ? AND user_id = ?", (org_id, user_id)
        ).fetchone()
        if target_role is None:
            raise OrgError("missing", lang)
        if target_role["role"] == OWNER:
            owners = conn.execute(
                "SELECT COUNT(*) FROM memberships WHERE org_id = ? AND role = ?", (org_id, OWNER)
            ).fetchone()[0]
            if int(owners) <= 1:
                raise OrgError("last_owner", lang)
        cur = conn.execute(
            "DELETE FROM memberships WHERE org_id = ? AND user_id = ?", (org_id, user_id)
        )
        conn.execute(
            "INSERT INTO events (user_id, kind, detail, created_at) VALUES (?,?,?,?)",
            (actor_id, "member_removed", f"{org_id}:{user_id}", db.now()),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def set_role(org_id: str, actor_id: str, user_id: str, role: str, lang: str = "ar") -> bool:
    if not db.available():
        return False
    actor_role = role_of(org_id, actor_id)
    if actor_role is None:
        raise OrgError("not_member", lang)
    if actor_role != OWNER:
        raise OrgError("not_admin", lang)
    if role not in ROLES:
        raise OrgError("missing", lang)
    conn = db.connect()
    try:
        cur = conn.execute(
            "UPDATE memberships SET role = ? WHERE org_id = ? AND user_id = ?", (role, org_id, user_id)
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def rename(org_id: str, actor_id: str, name: str, lang: str = "ar") -> bool:
    if not db.available():
        return False
    actor_role = role_of(org_id, actor_id)
    if actor_role is None:
        raise OrgError("not_member", lang)
    if not can_manage(actor_role):
        raise OrgError("not_admin", lang)
    clean = (name or "").strip()[:MAX_ORG_NAME]
    if not clean:
        raise OrgError("no_name", lang)
    conn = db.connect()
    try:
        cur = conn.execute("UPDATE organizations SET name = ? WHERE id = ?", (clean, org_id))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def ensure_personal(user_id: str, name: str = "", lang: str = "ar") -> Org:
    """أول شركة للمستخدم: بتتعمل لوحده أول مرة، وبتاخد مشاريعه القديمة معاها."""
    existing = for_user(user_id)
    if existing:
        return existing[0]
    org = create(user_id, name or "شركتي", lang)
    adopt_projects(org.id, user_id)
    return org


def adopt_projects(org_id: str, user_id: str) -> int:
    """المشاريع اللي اتحفظت قبل الشركات بتتنقل لشركة صاحبها."""
    if not db.available():
        return 0
    conn = db.connect()
    try:
        cur = conn.execute(
            "UPDATE projects SET org_id = ? WHERE org_id IS NULL AND user_id = ?", (org_id, user_id)
        )
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def set_branding(org_id: str, actor_id: str, brand_name: str = "", accent: str = "",
                 logo: str = "", lang: str = "ar") -> bool:
    """العلامة التجارية للشركة: الاسم اللي العميل بيشوفه، اللون، والشعار."""
    if not db.available():
        return False
    actor_role = role_of(org_id, actor_id)
    if actor_role is None:
        raise OrgError("not_member", lang)
    if not can_manage(actor_role):
        raise OrgError("not_admin", lang)
    clean_name = (brand_name or "").strip()[:MAX_ORG_NAME]
    clean_accent = (accent or "").strip()[:7]
    if clean_accent and not clean_accent.startswith("#"):
        clean_accent = "#" + clean_accent
    conn = db.connect()
    try:
        cur = conn.execute(
            "UPDATE organizations SET brand_name = ?, accent = ?, logo = ? WHERE id = ?",
            (clean_name, clean_accent, (logo or "").strip()[:200000], org_id),
        )
        conn.execute(
            "INSERT INTO events (user_id, kind, detail, created_at) VALUES (?,?,?,?)",
            (actor_id, "branding_set", clean_name or "(default)", db.now()),
        )
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()
