"""اختبار الحسابات والمشاريع من غير Streamlit. التشغيل: python tests/test_backend.py"""

from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["ADC_DATA_DIR"] = tempfile.mkdtemp(prefix="adc-test-")

import pandas as pd  # noqa: E402

from adc import auth, db, director, ingest, pipeline, plugins, projects, service  # noqa: E402

passed = 0
failed: list[str] = []


def check(name: str, condition: bool, detail: str = "") -> None:
    global passed
    if condition:
        passed += 1
        print(f"  ok  {name}")
    else:
        failed.append(f"{name} {detail}".strip())
        print(f"  FAIL {name} {detail}")


def expect_error(name: str, code: str, call) -> None:
    try:
        call()
    except (auth.AuthError, projects.ProjectError) as error:
        check(name, error.code == code, f"(got {error.code})")
    else:
        check(name, False, "(no error raised)")


print("== storage")
check("db initialises", db.available(), db.last_error())

print("== signup validation")
expect_error("rejects bad email", "bad_email", lambda: service.signup("nope", "12345678", "متجر"))
expect_error("rejects short password", "short_password", lambda: service.signup("a@b.co", "123", "متجر"))
expect_error("rejects empty name", "name_required", lambda: service.signup("a@b.co", "12345678", "  "))

print("== signup + login")
first = service.signup("Owner@Shop.com ", "s3cret-pass", "متجر النور")
check("signup returns a user", first.user is not None and first.user.email == "owner@shop.com")
check("signup returns a session token", bool(first.token))
expect_error("duplicate email rejected", "email_taken", lambda: service.signup("owner@shop.com", "s3cret-pass", "تاني"))
expect_error("wrong password rejected", "bad_credentials", lambda: service.login("owner@shop.com", "wrong-pass"))
second = service.login("OWNER@shop.com", "s3cret-pass")
check("login works with normalised email", second.user is not None and second.user.id == first.user.id)
check("login gives a different token", second.token != first.token)

print("== session restore")
check("token restores the user", service.restore(first.token).user.id == first.user.id)
check("garbage token restores nothing", service.restore("nope").user is None)
check("empty token restores nothing", service.restore(None).user is None)

print("== password storage")
conn = db.connect()
row = conn.execute("SELECT pass_hash, salt FROM users WHERE id = ?", (first.user.id,)).fetchone()
conn.close()
check("password is not stored in clear", "s3cret-pass" not in row["pass_hash"])
check("hash is 64 hex chars", len(row["pass_hash"]) == 64 and all(c in "0123456789abcdef" for c in row["pass_hash"]))
other = service.signup("other@shop.com", "s3cret-pass", "متجر تاني")
conn = db.connect()
row2 = conn.execute("SELECT pass_hash, salt FROM users WHERE id = ?", (other.user.id,)).fetchone()
conn.close()
check("same password, different salt", row2["salt"] != row["salt"] and row2["pass_hash"] != row["pass_hash"])

print("== projects")
demo = (ROOT / "data" / "demo_sales.csv").read_bytes()
meta = {"rows": 2023, "score": 76, "revenue": 1602393.0, "business": "furniture"}
saved = service.save_project(first, "مبيعات ديسمبر", demo, "demo_sales.csv", None, meta)
check("project saved", saved.id.startswith("prj_") and saved.name == "مبيعات ديسمبر")
check("project keeps metadata", saved.meta.get("score") == 76)
listing = service.my_projects(first)
check("project shows in the list", len(listing) == 1 and listing[0].id == saved.id)
check("other user sees nothing", service.my_projects(other) == [])
project, raw = service.open_project(first, saved.id)
check("payload round-trips byte for byte", raw == demo)
expect_error("cannot open another user's project", "missing", lambda: service.open_project(other, saved.id))
check("cannot delete another user's project", service.delete_project(other, saved.id) is False)
check("owner can delete", service.delete_project(first, saved.id) is True)
check("list is empty after delete", service.my_projects(first) == [])

print("== free plan limit")
for index in range(projects.FREE_MAX_PROJECTS):
    service.save_project(other, f"مشروع {index}", b"a,b\n1,2\n", "small.csv", None, {})
check("free plan holds 25", service.project_count(other) == projects.FREE_MAX_PROJECTS)
expect_error("26th is refused", "limit", lambda: service.save_project(other, "زيادة", b"a\n1\n", "small.csv", None, {}))
expect_error("oversized payload refused", "too_big",
             lambda: service.save_project(other, "كبير", b"x" * (projects.MAX_PAYLOAD_BYTES + 1), "big.csv", None, {}))

print("== upload cap")
check("cap is 10 MB", ingest.MAX_UPLOAD_MB == 10 and ingest.MAX_UPLOAD_BYTES == 10 * 1024 * 1024,
      str(ingest.MAX_UPLOAD_BYTES))
over_message = ""
try:
    ingest.read_table(b"x" * (ingest.MAX_UPLOAD_BYTES + 1), "big.csv")
except ingest.ReadError as exc:
    over_message = str(exc)
check("file over the cap is refused", "10" in over_message, over_message or "no error raised")
check("saving uses the same cap", projects.MAX_PAYLOAD_BYTES == ingest.MAX_UPLOAD_BYTES,
      str(projects.MAX_PAYLOAD_BYTES))
small_frame, _ = ingest.read_table("date,amount\n2026-01-01,100\n2026-01-02,200\n".encode(), "small.csv")
check("file under the cap still reads", len(small_frame) == 2, str(len(small_frame)))

print("== plugins")
# customer A: 3 orders, last one at the end of the file -> champion
# customer B: 1 order long ago -> lapsed
# customer C: 2 orders inside the last 60 days -> loyal
today = pd.Timestamp("2026-12-01")
orders = [
    ("A", today - pd.Timedelta(days=1), 100.0),
    ("A", today - pd.Timedelta(days=20), 100.0),
    ("A", today - pd.Timedelta(days=40), 100.0),
    ("B", today - pd.Timedelta(days=200), 300.0),
    ("C", today - pd.Timedelta(days=10), 200.0),
    ("C", today - pd.Timedelta(days=45), 200.0),
]
plugin_frame = pd.DataFrame(orders, columns=["العميل", "التاريخ", "الإيراد"])
plugin_roles = {"customer": "العميل", "date": "التاريخ", "revenue": "الإيراد"}
results = plugins.run_all(plugin_frame, plugin_roles, "ar")
check("installed plugin ran", len(results) == 1 and not results[0].skipped, str([r.skipped for r in results]))
rfm = results[0]
segments = dict(zip(rfm.table.iloc[:, 0].tolist(), rfm.table.iloc[:, 1].tolist()))
check("champion counted", segments.get("أبطال") == 1, str(segments))
check("loyal counted", segments.get("مخلصين") == 1, str(segments))
check("lapsed counted", segments.get("راحوا") == 1, str(segments))
repeat = [r for r in rfm.rows if r["key"] == "repeat"][0]["value"]
check("repeat share is 2 of 3", repeat.startswith("66.7"), repeat)
risk = [r for r in rfm.rows if r["key"] == "risk"][0]["value"]
check("revenue at risk is B's 300", "300" in risk, risk)
check("plugin rows carry the card keys",
      all({"label", "value", "delta", "hint"} <= set(r) for r in rfm.rows),
      str([sorted(r) for r in rfm.rows]))
missing = plugins.run_all(plugin_frame, {"customer": "العميل"}, "ar")
check("plugin says what column it needs", "date" in missing[0].skipped, missing[0].skipped)
empty = plugins.run_all(plugin_frame.head(0), plugin_roles, "ar")
check("empty frame is skipped, not crashed", empty[0].table is None, str(empty[0].skipped))

print("== director")
csv = ["date,order_id,customer,product,quantity,price"]
rows = [
    ("2026-10-03", "O1", "A", "P1", 2, 100), ("2026-10-11", "O2", "B", "P2", 1, 120),
    ("2026-10-19", "O3", "A", "P1", 1, 100), ("2026-10-27", "O4", "C", "P1", 3, 100),
    ("2026-11-02", "O5", "A", "P2", 1, 120), ("2026-11-09", "O6", "B", "P1", 2, 100),
    ("2026-11-18", "O7", "C", "P1", 1, 100), ("2026-11-25", "O8", "D", "P1", 4, 100),
    ("2026-12-02", "O9", "A", "P1", 2, 100), ("2026-12-07", "O10", "B", "P1", 1, 100),
]
for row in rows:
    csv.append(",".join(str(value) for value in row))
analysis = pipeline.analyze("\n".join(csv).encode(), "orders.csv", None, "ar")
snap = director.snapshot(analysis)
check("snapshot reads the revenue", snap["revenue"] and snap["revenue"] > 0, str(snap["revenue"]))
check("snapshot counts rows", snap["rows"] == 10, str(snap["rows"]))
check("snapshot keeps the last month", snap["last_month"] is not None, str(snap["last_month"]))

first_findings = director.compare(None, snap, "ar")
check("no revenue claim on a first run",
      not any("الإيراد" in f["title"] for f in first_findings), str([f["title"] for f in first_findings]))

worse = dict(snap)
worse["revenue"] = round(snap["revenue"] * 0.5, 2)
worse["quality"] = (snap["quality"] or 100) - 10
worse["customers"] = max(1, (snap["customers"] or 2) - 5)
findings = director.compare(snap, worse, "ar")
titles = [f["title"] for f in findings]
check("revenue drop is flagged", any("نزل" in t for t in titles), str(titles))
check("quality drop is flagged", any("جودة" in t for t in titles), str(titles))
check("revenue drop ranks first", "نزل" in findings[0]["title"], str(titles))
check("every finding carries a priority", all("priority" in f and f["priority"] > 0 for f in findings), str(findings))
check("findings are sorted by priority",
      [f["priority"] for f in findings] == sorted([f["priority"] for f in findings], reverse=True), "")

text = director.brief(findings, "ar")
check("brief lists the top finding with its number", "الإيراد نزل" in text, text)
check("brief is capped at five lines", len(text.splitlines()) <= 6, str(len(text.splitlines())))

fresh_run = {"findings": findings[:1]}
check("the card shows the fresh run only",
      director.visible_findings(findings, fresh_run) == findings[:1], str(director.visible_findings(findings, fresh_run)))
check("no fresh run means the stored one",
      director.visible_findings(findings, None) == findings, "")
check("nothing stored and nothing fresh means nothing shown",
      director.visible_findings(None, None) == [], "")
one = director.brief(findings[:1], "ar")
check("a single finding is worded in the singular", one.splitlines()[0].startswith("حاجة واحدة"), one.splitlines()[0])
first_run = director.run(analysis, project_id="proj-director", org_id="org-1", lang="ar")
second_run = director.run(analysis, project_id="proj-director", org_id="org-1", lang="ar")
check("first run says it is the first", first_run["first_run"] is True, str(first_run["first_run"]))
check("second run compares with the stored one", second_run["first_run"] is False, str(second_run["first_run"]))
check("unchanged data raises no revenue alarm",
      not any("الإيراد" in f["title"] for f in second_run["findings"]), str([f["title"] for f in second_run["findings"]]))
check("the stored run comes back", director.latest("proj-director")["snapshot"]["rows"] == 10, "")
stored_titles = [f["title"] for f in director.latest("proj-director")["findings"]]
check("a stored run keeps one copy of each finding",
      len(stored_titles) == len(set(stored_titles)), str(stored_titles))

check("decision is recorded", director.record_decision("risk", "dismissed") is True, "")

print("== logout")
service.logout(first.token)
check("logged out token stops working", service.restore(first.token).user is None)
check("other session still valid", service.restore(second.token).user is not None)

print("== audit log")
conn = db.connect()
kinds = {r["kind"] for r in conn.execute("SELECT kind FROM events").fetchall()}
conn.close()
check("events recorded", {"signup", "login", "project_saved", "project_deleted"} <= kinds, str(kinds))

print()
print(f"passed {passed}, failed {len(failed)}")
if failed:
    for item in failed:
        print("  -", item)
    sys.exit(1)
print("ALL BACKEND TESTS PASSED")
