"""المدير الرقمي — النسخة الأولى (v1).

اللي بيعمله فعليًا: بياخد نتيجة التحليل، بيحوّلها لقطة أرقام صغيرة، بيقارنها بآخر
لقطة محفوظة لنفس المشروع، وبيطلع قايمة حاجات محتاجة قرار مرتبة بالأهمية، وجملة
عربي مختصرة. **بيقترح ومش بينفّذ**: مفيش أي تعديل على بيانات العميل ولا إرسال خارجي.

اللي مش موجود هنا (ولازم يتقال صريح): مفيش جدولة جوه التطبيق. التشغيل بيتم لما حد
بينده (سكربت أو مهمة مجدولة من برّه)، ولو محدش شغّله مفيش حاجة بتحصل.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

from . import db

_DDL_RUNS = """
CREATE TABLE IF NOT EXISTS director_runs (
  id TEXT PRIMARY KEY,
  project_id TEXT,
  org_id TEXT,
  ran_at TEXT,
  snapshot TEXT,
  findings TEXT
)
"""

_DDL_ACTIONS = """
CREATE TABLE IF NOT EXISTS director_actions (
  id TEXT PRIMARY KEY,
  kind TEXT,
  decision TEXT,
  created_at TEXT
)
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ensure(conn) -> None:
    conn.execute(_DDL_RUNS)
    conn.execute(_DDL_ACTIONS)
    conn.commit()


# --- the numbers we compare --------------------------------------------------


def snapshot(analysis: dict) -> dict:
    """The handful of numbers the director compares between runs."""
    kpis = analysis["kpis"]
    quality = analysis.get("quality") or {}
    monthly = getattr(kpis, "monthly", None)
    last_month = prev_month = None
    if monthly is not None and len(monthly) >= 1:
        column = monthly.columns[-1]
        last_month = float(monthly[column].iloc[-1])
        if len(monthly) >= 2:
            prev_month = float(monthly[column].iloc[-2])
    return {
        "rows": int(getattr(kpis, "rows", 0) or 0),
        "revenue": _num(getattr(kpis, "revenue_total", None)),
        "orders": _num(getattr(kpis, "orders", None)),
        "aov": _num(getattr(kpis, "aov", None)),
        "customers": _num(getattr(kpis, "customers_count", None)),
        "repeat_rate": _num(getattr(kpis, "repeat_rate", None)),
        "product_concentration": _num(getattr(kpis, "product_concentration", None)),
        "customer_concentration": _num(getattr(kpis, "customer_concentration", None)),
        "quality": _num(quality.get("score") if isinstance(quality, dict) else None),
        "anomalies": len(analysis.get("anomalies") or []),
        "alerts": len(analysis.get("alerts") or []),
        "last_month": _num(last_month),
        "prev_month": _num(prev_month),
        "date_max": str(getattr(kpis, "date_max", "") or ""),
        "ran_for": _now(),
    }


def _num(value):
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if number != number else round(number, 4)  # NaN check


def _pct_change(old, new):
    if not old or old == 0 or new is None:
        return None
    return (new - old) / abs(old) * 100.0


# --- the findings ------------------------------------------------------------


def compare(prev: dict | None, curr: dict, lang: str = "ar") -> list[dict]:
    """Rule-based findings. Every number in the text comes from the two snapshots."""
    ar = lang == "ar"
    found: list[dict] = []

    revenue, old_revenue = curr.get("revenue"), (prev or {}).get("revenue")
    change = _pct_change(old_revenue, revenue)
    if change is not None and abs(change) >= 10:
        up = change > 0
        found.append({
            "kind": "opportunity" if up else "risk",
            "title": ("الإيراد زاد" if up else "الإيراد نزل") if ar else ("Revenue up" if up else "Revenue down"),
            "detail": (f"{abs(change):.1f}% عن آخر تشغيل ({old_revenue:,.0f} ← {revenue:,.0f})" if ar
                       else f"{abs(change):.1f}% vs the last run ({old_revenue:,.0f} -> {revenue:,.0f})"),
            "impact": abs((revenue or 0) - (old_revenue or 0)),
            "confidence": 0.95,
            "cost": 2,
        })

    quality, old_quality = curr.get("quality"), (prev or {}).get("quality")
    if quality is not None and old_quality is not None and old_quality - quality >= 5:
        found.append({
            "kind": "risk",
            "title": "جودة البيانات نزلت" if ar else "Data quality dropped",
            "detail": (f"{old_quality:.0f} ← {quality:.0f} من 100" if ar else f"{old_quality:.0f} -> {quality:.0f} of 100"),
            "impact": old_quality - quality,
            "confidence": 1.0,
            "cost": 1,
        })

    new_anomalies = curr.get("anomalies", 0) - (prev or {}).get("anomalies", 0)
    if prev is not None and new_anomalies >= 2:
        found.append({
            "kind": "risk",
            "title": "نقاط شاذة جديدة" if ar else "New anomalies",
            "detail": (f"{new_anomalies} نقطة زيادة عن آخر تشغيل" if ar else f"{new_anomalies} more than the last run"),
            "impact": float(new_anomalies),
            "confidence": 0.8,
            "cost": 1,
        })

    concentration = curr.get("product_concentration")  # already a percentage (0-100)
    if concentration is not None and concentration >= 40 and revenue:
        found.append({
            "kind": "risk",
            "title": "الاعتماد على منتج واحد" if ar else "One product carries the shop",
            "detail": (f"أكبر منتج بياخد {concentration:.1f}% من الإيراد" if ar
                       else f"the top product is {concentration:.1f}% of revenue"),
            "impact": concentration / 100.0 * revenue,
            "confidence": 1.0,
            "cost": 3,
        })

    customers, old_customers = curr.get("customers"), (prev or {}).get("customers")
    drop = _pct_change(old_customers, customers)
    if drop is not None and drop <= -10:
        found.append({
            "kind": "risk",
            "title": "عدد العملاء قل" if ar else "Fewer customers",
            "detail": (f"{abs(drop):.1f}% أقل من آخر تشغيل ({old_customers:,.0f} ← {customers:,.0f})" if ar
                       else f"{abs(drop):.1f}% fewer ({old_customers:,.0f} -> {customers:,.0f})"),
            "impact": abs((old_customers or 0) - (customers or 0)),
            "confidence": 0.9,
            "cost": 2,
        })

    stale = _stale_days(curr.get("date_max"))
    if stale is not None and stale >= 7:
        days_word = "أيام" if 3 <= stale <= 10 else "يوم"
        found.append({
            "kind": "risk",
            "title": "البيانات قديمة" if ar else "The data is old",
            "detail": (f"آخر تاريخ في الملف قبل {stale} {days_word} من النهارده" if ar
                       else f"the newest row is {stale} days old"),
            "impact": 0.0,
            "confidence": 1.0,
            "cost": 1,
            "fixed_weight": 0.5,  # no money figure exists for this one, so it is not invented
        })

    return rank(found, weights())


def _stale_days(date_max) -> int | None:
    if not date_max:
        return None
    try:
        newest = datetime.fromisoformat(str(date_max)[:19])
    except ValueError:
        return None
    return max(0, (datetime.now() - newest).days)


def rank(findings: list[dict], weights: dict | None = None) -> list[dict]:
    """Priority = impact share x confidence / expected effort, times the learned weight."""
    if not findings:
        return []
    weights = weights or {}
    biggest = max((f["impact"] for f in findings), default=0) or 1.0
    for item in findings:
        share = item.get("fixed_weight")
        if share is None:
            share = item["impact"] / biggest
        learned = weights.get(item["kind"], 1.0)
        item["priority"] = round((share * item["confidence"] / item["cost"]) * learned, 4)
        item["why"] = (f"impact {share:.0%} x confidence {item['confidence']:.0%} / effort {item['cost']}")
    return sorted(findings, key=lambda f: f["priority"], reverse=True)


# --- the sentence the user reads --------------------------------------------


def visible_findings(stored: list[dict] | None, fresh: dict | None) -> list[dict]:
    """What the project card shows: the run that just happened, otherwise the stored one.

    Never both - the click handler and the stored run describe the same pass, and showing
    them together printed every finding twice.
    """
    if fresh is not None:
        return list(fresh.get("findings") or [])
    return list(stored or [])


def brief(findings: list[dict], lang: str = "ar", limit: int = 5) -> str:
    ar = lang == "ar"
    if not findings:
        return ("مفيش تغيير جوهري عن آخر تشغيل." if ar else "Nothing material changed since the last run.")
    count = len(findings)
    if ar:
        head = ("حاجة واحدة محتاجة قرارك:" if count == 1
                else (f"{count} حاجات محتاجة قرارك، الأهم الأول:" if count <= 10
                      else f"{count} حاجة محتاجة قرارك، الأهم الأول:"))
    else:
        head = (f"{count} thing needs a decision:" if count == 1
                else f"{count} things need a decision, most important first:")
    lines = [head]
    for item in findings[:limit]:
        lines.append(f"• {item['title']} — {item['detail']}")
    return "\n".join(lines)


# --- storage + the one entry point ------------------------------------------


def weights() -> dict:
    """Accepting a kind of finding makes it louder; dismissing it makes it quieter."""
    try:
        conn = db.connect()
    except Exception:
        return {}
    try:
        _ensure(conn)
        rows = conn.execute("SELECT kind, decision FROM director_actions").fetchall()
    except Exception:
        return {}
    finally:
        try:
            conn.close()
        except Exception:
            pass
    out: dict[str, float] = {}
    for row in rows:
        kind = row["kind"]
        step = 0.1 if row["decision"] == "accepted" else -0.15
        out[kind] = out.get(kind, 1.0) + step
    return {kind: max(0.5, min(1.5, value)) for kind, value in out.items()}


def record_decision(kind: str, decision: str) -> bool:
    if decision not in ("accepted", "dismissed"):
        return False
    conn = db.connect()
    _ensure(conn)
    conn.execute(
        "INSERT INTO director_actions (id, kind, decision, created_at) VALUES (?, ?, ?, ?)",
        (uuid.uuid4().hex, kind, decision, _now()),
    )
    conn.commit()
    conn.close()
    return True


def latest(project_id: str) -> dict | None:
    conn = db.connect()
    _ensure(conn)
    row = conn.execute(
        "SELECT ran_at, snapshot, findings FROM director_runs WHERE project_id = ? ORDER BY ran_at DESC LIMIT 1",
        (project_id,),
    ).fetchone()
    conn.close()
    if row is None:
        return None
    return {"ran_at": row["ran_at"], "snapshot": json.loads(row["snapshot"]), "findings": json.loads(row["findings"])}


def store(project_id: str, org_id: str, snap: dict, findings: list[dict]) -> str:
    run_id = uuid.uuid4().hex
    conn = db.connect()
    _ensure(conn)
    conn.execute(
        "INSERT INTO director_runs (id, project_id, org_id, ran_at, snapshot, findings) VALUES (?, ?, ?, ?, ?, ?)",
        (run_id, project_id, org_id, snap["ran_for"], json.dumps(snap, ensure_ascii=False),
         json.dumps(findings, ensure_ascii=False)),
    )
    conn.commit()
    conn.close()
    return run_id


def run(analysis: dict, project_id: str = "", org_id: str = "", lang: str = "ar") -> dict:
    """One director pass: compare with the last stored run, save this one, return the brief."""
    snap = snapshot(analysis)
    previous = latest(project_id) if project_id else None
    findings = compare(previous["snapshot"] if previous else None, snap, lang)
    if project_id:
        store(project_id, org_id, snap, findings)
    return {
        "first_run": previous is None,
        "ran_at": snap["ran_for"],
        "findings": findings,
        "brief": brief(findings, lang),
        "snapshot": snap,
    }
