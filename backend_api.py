"""API خلفي بسيط (مكتبة بايثون القياسية بس) بيستخدم نفس طبقة الخدمة.

    python backend_api.py --port 8080

الغرض: نثبت إن الواجهة الخلفية مستقلة عن Streamlit، فأي واجهة تانية (موبايل، Next.js،
سكريبت عميل) تقدر تستخدم نفس التحليل والحسابات والمشاريع من غير ما تعيد كتابة حاجة.

كل المسارات تحت /v1 وبتاخد JSON. التوكن بيتبعت في هيدر Authorization: Bearer <token>.
"""

from __future__ import annotations

import argparse
import base64
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from adc import service

MAX_BODY = 40 * 1024 * 1024


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def _user_payload(user) -> dict:
    return {"id": user.id, "email": user.email, "name": user.name, "plan": user.plan}


def _project_payload(project) -> dict:
    return {
        "id": project.id,
        "name": project.name,
        "filename": project.filename,
        "sheet": project.sheet,
        "created_at": project.created_at,
        "size_bytes": project.size_bytes,
        "meta": project.meta,
    }


def _session_from_headers(headers) -> service.Session:
    raw = headers.get("Authorization") or ""
    token = raw[7:].strip() if raw.lower().startswith("bearer ") else ""
    session = service.restore(token)
    if not session.signed_in:
        raise ApiError(401, "unauthorized", "Missing or expired token.")
    return session


class Handler(BaseHTTPRequestHandler):
    server_version = "ADC/1.0"

    def log_message(self, fmt, *args):  # هادي: مفيش طباعة لكل طلب
        return

    def _send(self, status: int, payload: dict | bytes, content_type: str = "application/json") -> None:
        if isinstance(payload, dict):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        else:
            body = payload
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > MAX_BODY:
            raise ApiError(413, "too_big", "Request body too large.")
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception:
            raise ApiError(400, "bad_json", "Body must be JSON.")

    def _route(self, method: str) -> None:
        path = urlparse(self.path).path.rstrip("/") or "/"
        try:
            if path == "/health":
                return self._send(200, {"ok": True, "storage": service.storage_ok()})
            if path == "/v1/auth/signup" and method == "POST":
                data = self._body()
                session = service.signup(
                    data.get("email", ""), data.get("password", ""), data.get("name", ""), "en"
                )
                return self._send(201, {"token": session.token, "user": _user_payload(session.user)})
            if path == "/v1/auth/login" and method == "POST":
                data = self._body()
                session = service.login(data.get("email", ""), data.get("password", ""), "en")
                return self._send(200, {"token": session.token, "user": _user_payload(session.user)})
            if path == "/v1/me" and method == "GET":
                session = _session_from_headers(self.headers)
                return self._send(200, {"user": _user_payload(session.user)})
            if path == "/v1/projects" and method == "GET":
                session = _session_from_headers(self.headers)
                return self._send(200, {"projects": [_project_payload(p) for p in service.my_projects(session)]})
            if path == "/v1/projects" and method == "POST":
                session = _session_from_headers(self.headers)
                data = self._body()
                try:
                    raw = base64.b64decode(data.get("content_base64", ""), validate=True)
                except Exception:
                    raise ApiError(400, "bad_base64", "content_base64 must be base64.")
                project = service.save_project(
                    session,
                    data.get("name", ""),
                    raw,
                    data.get("filename", "upload.csv"),
                    data.get("sheet"),
                    data.get("meta") or {},
                    "en",
                )
                return self._send(201, {"project": _project_payload(project)})
            if path.startswith("/v1/projects/"):
                session = _session_from_headers(self.headers)
                rest = path[len("/v1/projects/"):]
                project_id, _, tail = rest.partition("/")
                if method == "GET" and tail == "file":
                    project, raw = service.open_project(session, project_id, "en")
                    return self._send(200, raw, "application/octet-stream")
                if method == "DELETE" and not tail:
                    return self._send(200, {"deleted": service.delete_project(session, project_id)})
                if method == "GET" and not tail:
                    project, _ = service.open_project(session, project_id, "en")
                    return self._send(200, {"project": _project_payload(project)})
            raise ApiError(404, "not_found", "No such route.")
        except ApiError as error:
            return self._send(error.status, {"error": error.code, "message": error.message})
        except (service.AuthError, service.ProjectError) as error:
            status = 401 if isinstance(error, service.AuthError) else 400
            return self._send(status, {"error": error.code, "message": error.message})

    def do_GET(self):
        self._route("GET")

    def do_POST(self):
        self._route("POST")

    def do_DELETE(self):
        self._route("DELETE")


def main() -> None:
    parser = argparse.ArgumentParser(description="AI Data Consultant backend API")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"API on http://{args.host}:{args.port}  (GET /health)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
