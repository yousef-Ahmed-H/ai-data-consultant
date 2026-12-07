"""الواجهة الخلفية اللي الواجهة الأمامية بتستخدمها.

الواجهة (Streamlit النهارده، وأي واجهة تانية بعد كده) مش بتكلّم قاعدة البيانات مباشرة،
بس بتنادي الدوال اللي هنا. عشان كده ممكن نضيف API HTTP أو واجهة ويب تانية من غير ما نلمس التحليل.

من نسخة v2.2: الشغل بقى مربوط بالشركة (org) مش بالمستخدم. المستخدم عضو في شركة أو أكتر،
والجلسة بتحمل الشركة النشطة ودوره فيها.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import auth, orgs, projects
from .auth import AuthError, User
from .orgs import Org, OrgError, Member
from .projects import Project, ProjectError

__all__ = [
    "AuthError", "ProjectError", "OrgError", "User", "Project", "Session", "Org", "Member",
    "storage_ok", "signup", "login", "restore", "logout",
    "save_project", "my_projects", "open_project", "delete_project", "project_count",
    "my_orgs", "switch_org", "create_org", "rename_org", "org_members", "add_member",
    "remove_member", "set_member_role", "can_manage",
    "branding", "set_branding",
]


@dataclass
class Session:
    user: User | None = None
    token: str | None = None
    org_id: str | None = None
    org_name: str = ""
    role: str = ""
    orgs: list[Org] = field(default_factory=list)
    brand_name: str = ""
    accent: str = ""
    logo: str = ""

    @property
    def signed_in(self) -> bool:
        return self.user is not None

    @property
    def can_manage(self) -> bool:
        return orgs.can_manage(self.role)

    def with_org(self, org: Org) -> "Session":
        self.org_id = org.id
        self.org_name = org.name
        self.role = org.role
        self.brand_name = org.brand_name
        self.accent = org.accent
        self.logo = org.logo
        return self

    @property
    def display_name(self) -> str:
        return self.brand_name or self.org_name


def storage_ok() -> bool:
    return auth.db.available()


def _attach_org(session: Session, org_id: str | None = None) -> Session:
    """بيربط الجلسة بشركة: اللي اتطلبت لو هو عضو فيها، وإلا أول شركة عنده."""
    if not session.user:
        return session
    available = orgs.for_user(session.user.id)
    session.orgs = available
    if not available:
        org = orgs.ensure_personal(session.user.id, session.user.name)
        available = [org]
        session.orgs = available
    chosen = None
    if org_id:
        chosen = next((o for o in available if o.id == org_id), None)
    if chosen is None:
        chosen = available[0]
    return session.with_org(chosen)


def signup(email: str, password: str, name: str = "", lang: str = "ar") -> Session:
    user = auth.signup(email, password, name, lang)
    token = auth.create_session(user.id)
    session = Session(user=user, token=token)
    org = orgs.ensure_personal(user.id, name or "", lang)
    session.orgs = orgs.for_user(user.id)
    return session.with_org(org)


def login(email: str, password: str, lang: str = "ar") -> Session:
    user = auth.login(email, password, lang)
    token = auth.create_session(user.id)
    return _attach_org(Session(user=user, token=token))


def restore(token: str | None, org_id: str | None = None) -> Session:
    user = auth.user_for_token(token)
    session = Session(user=user, token=token if user else None)
    return _attach_org(session, org_id) if user else session


def logout(token: str | None) -> None:
    auth.drop_session(token)


# --- الشركات ---------------------------------------------------------------

def my_orgs(session: Session) -> list[Org]:
    if not session.user:
        return []
    session.orgs = orgs.for_user(session.user.id)
    return session.orgs


def switch_org(session: Session, org_id: str, lang: str = "ar") -> Session:
    if not session.user:
        raise OrgError("not_member", lang)
    role = orgs.role_of(org_id, session.user.id)
    if role is None:
        raise OrgError("not_member", lang)
    org = orgs.get(org_id)
    if org is None:
        raise OrgError("missing", lang)
    org.role = role
    return session.with_org(org)


def create_org(session: Session, name: str, lang: str = "ar") -> Org:
    if not session.user:
        raise OrgError("not_member", lang)
    org = orgs.create(session.user.id, name, lang)
    session.orgs = orgs.for_user(session.user.id)
    session.with_org(org)
    return org


def rename_org(session: Session, name: str, lang: str = "ar") -> bool:
    if not session.user or not session.org_id:
        raise OrgError("not_member", lang)
    ok = orgs.rename(session.org_id, session.user.id, name, lang)
    if ok:
        session.org_name = name.strip()
        session.orgs = orgs.for_user(session.user.id)
    return ok


def org_members(session: Session) -> list[Member]:
    if not session.org_id:
        return []
    return orgs.members(session.org_id)


def add_member(session: Session, email: str, role: str = orgs.MEMBER, lang: str = "ar") -> Member:
    if not session.user or not session.org_id:
        raise OrgError("not_member", lang)
    return orgs.add_member(session.org_id, session.user.id, email, role, lang)


def remove_member(session: Session, user_id: str, lang: str = "ar") -> bool:
    if not session.user or not session.org_id:
        raise OrgError("not_member", lang)
    return orgs.remove_member(session.org_id, session.user.id, user_id, lang)


def set_member_role(session: Session, user_id: str, role: str, lang: str = "ar") -> bool:
    if not session.user or not session.org_id:
        raise OrgError("not_member", lang)
    return orgs.set_role(session.org_id, session.user.id, user_id, role, lang)


def branding(session: Session) -> dict:
    return {"brand_name": session.brand_name, "accent": session.accent, "logo": session.logo}


def set_branding(session: Session, brand_name: str, accent: str, logo: str, lang: str = "ar") -> bool:
    if not session.user or not session.org_id:
        raise OrgError("not_member", lang)
    ok = orgs.set_branding(session.org_id, session.user.id, brand_name, accent, logo, lang)
    if ok:
        session.brand_name = (brand_name or "").strip()
        session.accent = (accent or "").strip()
        session.logo = (logo or "").strip()
    return ok


def can_manage(session: Session) -> bool:
    return bool(session.user) and orgs.can_manage(session.role)


# --- المشاريع --------------------------------------------------------------

def _require_org(session: Session, lang: str) -> str:
    if not session.user or not session.org_id:
        raise ProjectError("missing", lang)
    return session.org_id


def save_project(session: Session, name: str, raw: bytes, filename: str, sheet: str | None,
                 meta: dict | None = None, lang: str = "ar") -> Project:
    org_id = _require_org(session, lang)
    return projects.save(org_id, session.user.id, name, raw, filename, sheet, meta, lang)


def my_projects(session: Session) -> list[Project]:
    if not session.user or not session.org_id:
        return []
    return projects.list_for(session.org_id)


def open_project(session: Session, project_id: str, lang: str = "ar") -> tuple[Project, bytes]:
    org_id = _require_org(session, lang)
    return projects.open_payload(org_id, project_id, lang)


def delete_project(session: Session, project_id: str) -> bool:
    if not session.user or not session.org_id:
        return False
    return projects.delete(session.org_id, project_id, session.user.id, privileged=can_manage(session))


def project_count(session: Session) -> int:
    if not session.user or not session.org_id:
        return 0
    return projects.count_for(session.org_id)
