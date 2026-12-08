"""The analysis pipeline, with no Streamlit in it.

Every step here was already in `app.py`; it lives here so the scheduled director
(and the tests) can run the same pipeline without a UI.
"""

from __future__ import annotations

import pandas as pd

from . import (
    alerts as alert_mod,
    anomalies as anomaly_mod,
    clean as clean_mod,
    detect,
    forecast as forecast_mod,
    ingest,
    kpis as kpi_mod,
    profile,
    scenario as scenario_mod,
    summary as summary_mod,
)

ROW_LIMIT = 500_000


def analyze(raw: bytes, filename: str, sheet: str | None, lang: str = "ar") -> dict:
    frame, meta = ingest.read_table(raw, filename, sheet)
    if len(frame) > ROW_LIMIT:
        raise ingest.ReadError(
            "الملف أكبر من 500 ألف صف. النسخة التجريبية بتحلل لحد 500 ألف صف — قسّم الملف أو ارفع شهر واحد."
            if lang == "ar" else
            "The file has more than 500,000 rows. This demo handles up to 500,000 — split the file or upload one month."
        )
    cleaned = clean_mod.clean_frame(frame)
    business, confidence, _reasons = detect.guess_business_type(cleaned.roles, list(cleaned.df.columns))
    kpis = kpi_mod.compute(cleaned.df, cleaned.roles, business, confidence)
    quality = profile.quality_report(cleaned, kpis, lang)
    summary = summary_mod.build(kpis, quality, cleaned, lang)
    forecast_obj = forecast_mod.build(cleaned.df, cleaned.roles, lang)
    anomaly_list = anomaly_mod.detect(cleaned.df, cleaned.roles, lang)
    alert_list = alert_mod.build(cleaned.df, cleaned.roles, kpis, anomaly_list, forecast_obj, quality, lang)
    base_window, base_label = scenario_mod.window(cleaned.df, cleaned.roles, 30)
    return {
        "frame": cleaned.df,
        "meta": meta,
        "cleaned": cleaned,
        "kpis": kpis,
        "quality": quality,
        "summary": summary,
        "business": business,
        "confidence": confidence,
        "forecast": forecast_obj,
        "anomalies": anomaly_list,
        "alerts": alert_list,
        "scenario_base": base_window,
        "scenario_label": base_label,
    }
