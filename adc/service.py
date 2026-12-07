"""الواجهة الخلفية اللي الواجهة الأمامية بتستخدمها.

الواجهة (Streamlit النهارده، وأي واجهة تانية بعد كده) مش بتكلّم قاعدة البيانات مباشرة،
بس بتنادي الدوال اللي هنا. عشان كده ممكن نضيف API HTTP أو واجهة ويب تانية من غير ما نلمس التحليل.
"""

from __future__ import annotations

from dataclasses import dataclass

from . import auth, projects
from .auth import AuthError, User
from .projects import Project, ProjectError

__all__ = [
    "AuthError", "ProjectError", "User", "Project", "Session",
    "storage_ok", "signup", "login", "restore", "logout",
    "save_project", "my_projects", "open_project", "delete_project", "project_count",
]


@dataclass
class Session:
    user: User | None = None
    token: str | None = None

    @property
    def signed_in(self) -> bool:
        return self.user is not None


def storage_ok() -> bool:
    return auth.db.available()


def signup(email: str, password: str, name: str = "", lang: str = "ar") -> Session:
    user = auth.signup(email, password, name, lang)
    token = auth.create_session(user.id)
    return Session(user=user, token=token)


def login(email: str, password: str, lang: str = "ar") -> Session:
    user = auth.login(email, password, lang)
    token = auth.create_session(user.id)
    return Session(user=user, token=token)


def restore(token: str | None) -> Session:
    user = auth.user_for_token(token)
    return Session(user=user, token=token if user else None)


def logout(token: str | None) -> None:
    auth.drop_session(token)


def save_project(session: Session, name: str, raw: bytes, filename: str, sheet: str | None,
                 meta: dict | None = None, lang: str = "ar") -> Project:
    if not session.user:
        raise ProjectError("missing", lang)
    return projects.save(session.user.id, name, raw, filename, sheet, meta, lang)


def my_projects(session: Session) -> list[Project]:
    if not session.user:
        return []
    return projects.list_for(session.user.id)


def open_project(session: Session, project_id: str, lang: str = "ar") -> tuple[Project, bytes]:
    if not session.user:
        raise ProjectError("missing", lang)
    return projects.open_payload(session.user.id, project_id, lang)


def delete_project(session: Session, project_id: str) -> bool:
    if not session.user:
        return False
    return projects.delete(session.user.id, project_id)


def project_count(session: Session) -> int:
    if not session.user:
        return 0
    return projects.count_for(session.user.id)
