#!/usr/bin/env python3
"""One director pass over every saved project.

Nothing inside the app schedules this. Run it by hand, from cron, or from the
GitHub Actions workflow in .github/workflows/director.yml (which needs the
DATABASE_URL secret). If it never runs, no check-ins happen - there is no
always-on agent behind this.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from adc import db, director, pipeline, projects  # noqa: E402


def main(limit: int = 100, lang: str = "ar") -> int:
    conn = db.connect()
    try:
        rows = conn.execute(
            "SELECT id, org_id, name FROM projects ORDER BY created_at DESC LIMIT ?", (limit,)
        ).fetchall()
    finally:
        conn.close()

    report = []
    for row in rows:
        if not row["org_id"]:
            report.append({"project": row["name"], "skipped": "no organization"})
            continue
        try:
            stored, raw = projects.open_payload(row["org_id"], row["id"], lang)
            analysis = pipeline.analyze(raw, stored.filename, stored.sheet, lang)
            outcome = director.run(analysis, row["id"], row["org_id"], lang)
        except Exception as exc:  # one broken project must not stop the rest
            report.append({"project": row["name"], "error": f"{type(exc).__name__}: {exc}"})
            continue
        report.append({
            "project": row["name"],
            "first_run": outcome["first_run"],
            "brief": outcome["brief"],
        })
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
