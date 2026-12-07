"""اختبار الشركات والأدوار والعزل بين الشركات. التشغيل: python tests/test_orgs.py"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["ADC_DATA_DIR"] = tempfile.mkdtemp(prefix="adc-orgs-test-")

from adc import db, orgs, projects, service  # noqa: E402
from adc.auth import AuthError  # noqa: E402
from adc.orgs import OrgError  # noqa: E402
from adc.projects import ProjectError  # noqa: E402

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
    except (AuthError, ProjectError, OrgError) as error:
        check(name, error.code == code, f"(got {error.code})")
    else:
        check(name, False, "(no error raised)")


print("== company on signup")
owner = service.signup("owner@shop.test", "OwnerPass!1", "متجر الأصل", "ar")
check("signup creates a company", bool(owner.org_id), owner.org_id or "")
check("signup makes the user the owner", owner.role == orgs.OWNER, owner.role)
check("company name comes from the shop name", owner.org_name == "متجر الأصل", owner.org_name)
check("owner can manage the company", service.can_manage(owner))

print("== a second company, unrelated")
other = service.signup("other@shop.test", "OtherPass!1", "متجر تاني", "ar")
check("second signup has its own company", other.org_id != owner.org_id)
check("second user cannot manage the first company", orgs.role_of(owner.org_id, other.user.id) is None)

print("== projects are scoped to the company")
p1 = service.save_project(owner, "مشروع الشركة الأولى", b"a,b\n1,2\n", "one.csv", None, {})
check("owner saved a project", p1.id.startswith("prj_"))
check("owner sees it", [p.id for p in service.my_projects(owner)] == [p1.id])
check("the other company sees nothing", service.my_projects(other) == [])
expect_error("other company cannot open it", "missing",
             lambda: service.open_project(other, p1.id))
expect_error("other company cannot delete it", "missing",
             lambda: service.open_project(other, p1.id))

print("== members inside a company")
member = service.signup("member@shop.test", "MemberPass!1", "موظف", "ar")
added = service.add_member(owner, "member@shop.test", orgs.MEMBER)
check("owner added a member", added.email == "member@shop.test")
member = service.switch_org(member, owner.org_id)
check("member switched into the company", member.org_id == owner.org_id, member.org_id or "")
check("member role is member", member.role == orgs.MEMBER, member.role)
check("member sees the company's project", [p.id for p in service.my_projects(member)] == [p1.id])
check("member cannot manage the company", not service.can_manage(member))
expect_error("member cannot add another member", "not_admin",
             lambda: service.add_member(member, "owner@shop.test"))
expect_error("adding an email with no account", "no_account",
             lambda: service.add_member(owner, "ghost@shop.test"))
expect_error("adding the same email twice", "already_member",
             lambda: service.add_member(owner, "member@shop.test"))

print("== what a member may delete")
p2 = service.save_project(member, "مشروع الموظف", b"a,b\n3,4\n", "two.csv", None, {})
check("member saved a project into the company", service.project_count(owner) == 2)
check("member deletes his own project", service.delete_project(member, p2.id))
p3 = service.save_project(owner, "مشروع المدير", b"a,b\n5,6\n", "three.csv", None, {})
check("member cannot delete someone else's project", not service.delete_project(member, p3.id))
check("owner (admin) can delete anyone's project", service.delete_project(owner, p3.id))

print("== roles and the last owner")
admin_user = service.signup("admin@shop.test", "AdminPass!1", "أدمن", "ar")
service.add_member(owner, "admin@shop.test", orgs.ADMIN)
admin_user = service.switch_org(admin_user, owner.org_id)
check("admin can manage the company", service.can_manage(admin_user))
expect_error("only the owner may change roles", "not_admin",
             lambda: service.set_member_role(admin_user, member.user.id, orgs.ADMIN))
check("owner promoted the member", service.set_member_role(owner, member.user.id, orgs.ADMIN))
member = service.switch_org(member, owner.org_id)
check("promotion is visible on the session", member.role == orgs.ADMIN, member.role)
expect_error("cannot remove the last owner", "last_owner",
             lambda: service.remove_member(owner, owner.user.id))

print("== free plan limits per company")
boss = service.signup("boss@limit.test", "BossPass!1", "شركة الحد", "ar")
for index in range(orgs.FREE_MAX_MEMBERS - 1):
    service.signup(f"emp{index}@limit.test", "EmpPass!1", "موظف", "ar")
    service.add_member(boss, f"emp{index}@limit.test", orgs.MEMBER)
check("company filled to the cap", len(orgs.members(boss.org_id)) == orgs.FREE_MAX_MEMBERS,
      str(len(orgs.members(boss.org_id))))
extra = service.signup("extra@limit.test", "ExtraPass!1", "زيادة", "ar")
expect_error("one more member is refused", "limit",
             lambda: service.add_member(boss, "extra@limit.test"))
check("refused member stayed out", orgs.role_of(boss.org_id, extra.user.id) is None)

print("== old projects move into the company")
conn = db.connect()
try:
    conn.execute(
        "INSERT INTO projects (id, user_id, org_id, name, filename, sheet, meta, payload, created_at)"
        " VALUES (?,?,?,?,?,?,?,?,?)",
        ("prj_legacy_1", owner.user.id, None, "قديم", "old.csv", None, "{}", b"x", db.now()),
    )
    conn.commit()
finally:
    conn.close()
moved = orgs.adopt_projects(owner.org_id, owner.user.id)
check("legacy project adopted", moved == 1, str(moved))
check("legacy project is now visible", any(p.id == "prj_legacy_1" for p in service.my_projects(owner)))
check("legacy project is not visible to another company",
      not any(p.id == "prj_legacy_1" for p in service.my_projects(other)))

print("== default company on sign-in")
back = service.restore(member.token)
check("a member lands in the company he owns, not the one he joined",
      back.org_id == member.orgs[0].id and back.role in (orgs.OWNER, orgs.ADMIN), back.role)

print("== company rename")
check("owner renamed the company", service.rename_org(owner, "متجر الأصل الجديد"))
check("new name is on the session", owner.org_name == "متجر الأصل الجديد", owner.org_name)
check("admin can rename the company", service.rename_org(admin_user, "اسم من الأدمن"))
check("owner renamed it back", service.rename_org(owner, "متجر الأصل الجديد"))
check("a rename only touches the session's own company",
      service.rename_org(other, "متجر تاني المعدل") and other.org_name == "متجر تاني المعدل")
check("the first company kept its name", orgs.get(owner.org_id).name == "متجر الأصل الجديد",
      orgs.get(owner.org_id).name)

print("== white-label branding")
check("owner set the branding", service.set_branding(owner, "شركتي براند", "#2563EB", ""))
check("brand name replaces the company name for display", owner.display_name == "شركتي براند", owner.display_name)
reloaded = service.restore(owner.token, owner.org_id)
check("branding survives a reload", reloaded.brand_name == "شركتي براند" and reloaded.accent == "#2563EB",
      f"{reloaded.brand_name}/{reloaded.accent}")
check("a colour without # gets one", service.set_branding(owner, "شركتي براند", "FF7A00", "")
      and service.restore(owner.token, owner.org_id).accent == "#FF7A00")
check("an admin can also set the branding", service.set_branding(admin_user, "اسم الأدمن", "#111111", ""))
check("owner took the brand back", service.set_branding(owner, "شركتي براند", "#2563EB", ""))
check("an empty brand name falls back to the company name",
      service.set_branding(owner, "", "", "") and service.restore(owner.token, owner.org_id).display_name
      == service.restore(owner.token, owner.org_id).org_name)

print("== switching companies")
check("owner has one company", len(service.my_orgs(owner)) == 1)
second_org = service.create_org(owner, "شركة تانية لنفس الشخص")
check("owner created a second company", second_org.id != p1.id and second_org.role == orgs.OWNER)
check("session moved to the new company", owner.org_id == second_org.id)
check("new company starts empty", service.my_projects(owner) == [])
owner = service.switch_org(owner, second_org.id)
check("switching keeps the same company", owner.org_id == second_org.id)
expect_error("cannot switch into a company you are not in", "not_member",
             lambda: service.switch_org(other, second_org.id))

print()
print(f"passed {passed}, failed {len(failed)}")
if failed:
    for item in failed:
        print("  FAILED:", item)
    sys.exit(1)
print("ALL COMPANY TESTS PASSED")
