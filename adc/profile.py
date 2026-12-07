"""Profiling and the data quality score.

The score is not a black box: every point deducted is a named reason with the
number that caused it, so the user can argue with it.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

TYPE_LABELS = {
    "number": ("رقم", "number"),
    "date": ("تاريخ", "date"),
    "text": ("نص", "text"),
    "bool": ("نعم/لا", "yes/no"),
}


def _type_key(series: pd.Series) -> str:
    if pd.api.types.is_datetime64_any_dtype(series):
        return "date"
    if pd.api.types.is_bool_dtype(series):
        return "bool"
    if pd.api.types.is_numeric_dtype(series):
        return "number"
    return "text"


def column_profile(frame: pd.DataFrame, lang: str = "ar") -> pd.DataFrame:
    rows = []
    total = max(len(frame), 1)
    for column in frame.columns:
        series = frame[column]
        kind = _type_key(series)
        non_null = int(series.notna().sum())
        missing_pct = (1 - non_null / total) * 100
        unique = int(series.nunique(dropna=True))
        top_value = ""
        try:
            modes = series.dropna().astype(str).mode()
            if len(modes):
                top_value = modes.iloc[0][:40]
        except Exception:
            top_value = ""
        rows.append({
            "العمود" if lang == "ar" else "Column": column,
            "النوع" if lang == "ar" else "Type": TYPE_LABELS[kind][0 if lang == "ar" else 1],
            "غير فاضي" if lang == "ar" else "Filled": non_null,
            "ناقص %" if lang == "ar" else "Missing %": round(missing_pct, 1),
            "قيم مختلفة" if lang == "ar" else "Distinct": unique,
            "أكتر قيمة" if lang == "ar" else "Most common": top_value,
        })
    return pd.DataFrame(rows)


def quality_report(clean_result, kpis, lang: str = "ar") -> dict:
    stats = clean_result.stats
    rows_in = max(stats.get("rows_in", 0), 1)
    rows_out = max(stats.get("rows_out", 0), 1)
    deductions: list[dict] = []

    def add(key: str, points: float, ar: str, en: str) -> None:
        points = round(float(points), 1)
        if points > 0:
            deductions.append({"key": key, "points": points, "ar": ar, "en": en})

    missing_pct = stats.get("missing_pct", 0.0)
    add("missing", min(25.0, missing_pct * 2.5),
        f"{missing_pct:.1f}% من خانات الملف فاضية ({stats.get('missing_cells', 0)} خانة)",
        f"{missing_pct:.1f}% of the file's cells are empty ({stats.get('missing_cells', 0)} cells)")

    duplicates = stats.get("duplicates", 0)
    if duplicates:
        pct = duplicates / rows_in * 100
        add("duplicates", min(12.0, pct * 4),
            f"{duplicates} صف مكرر ({pct:.1f}% من الصفوف) — اتشال",
            f"{duplicates} duplicate rows ({pct:.1f}% of rows) — removed")

    outliers = stats.get("outliers", 0)
    if outliers:
        pct = outliers / rows_out * 100
        pct_text = "<0.1%" if pct < 0.05 else f"{pct:.1f}%"
        add("outliers", min(10.0, pct * 10),
            f"{outliers} قيمة شاذة في «{stats.get('outlier_col', '')}» ({pct_text})",
            f"{outliers} outliers in \"{stats.get('outlier_col', '')}\" ({pct_text})")

    mismatch = stats.get("total_mismatch", 0)
    if mismatch:
        pct = mismatch / rows_out * 100
        add("totals", min(8.0, pct * 15),
            f"{mismatch} صف الإجمالي فيه مش مطابق للكمية × السعر ({pct:.1f}%)",
            f"{mismatch} rows where the total does not match quantity x price ({pct:.1f}%)")

    junk = stats.get("empty_cols", 0) + stats.get("unnamed_cols", 0)
    if junk:
        add("junk_cols", min(6.0, junk * 2),
            f"{junk} عمود فاضي أو زيادة من Excel",
            f"{junk} empty or Excel-generated column(s)")

    type_fixes = stats.get("type_fixes", [])
    messy_types = [fix for fix in type_fixes if len(fix) > 3 and fix[3] > 0]
    if type_fixes:
        add("types", min(6.0, len(messy_types) * 1.0),
            f"{len(type_fixes)} عمود كان مخزّن كنص واتحوّل لنوعه الصح، "
            f"منها {len(messy_types)} عمود فيه صيغ مختلطة (قيم مش قابلة للقراءة)",
            f"{len(type_fixes)} column(s) were stored as text and converted to the right type; "
            f"{len(messy_types)} of them mixed formats (unreadable values)")

    negative = stats.get("negative_qty", 0)
    if negative:
        pct = negative / rows_out * 100
        add("negative", min(4.0, pct * 8),
            f"{negative} صف بكمية سالبة ({pct:.1f}%) — مرتجعات غالبًا",
            f"{negative} rows with negative quantity ({pct:.1f}%) — likely returns")

    empty_rows = stats.get("empty_rows", 0)
    if empty_rows:
        pct = empty_rows / rows_in * 100
        add("empty_rows", min(3.0, pct * 10),
            f"{empty_rows} صف فاضي بالكامل — اتشال",
            f"{empty_rows} fully empty rows — removed")

    if kpis is not None and getattr(kpis, "product_concentration", None) and kpis.product_concentration > 60:
        add("concentration", 3.0,
            f"منتج واحد بيعمل {kpis.product_concentration:.0f}% من الإيراد — البيانات مركزة",
            f"one product is {kpis.product_concentration:.0f}% of revenue — the data is concentrated")

    total_points = sum(d["points"] for d in deductions)
    score = int(max(0, min(100, round(100 - total_points))))

    if score >= 90:
        grade_ar, grade_en = "ممتاز", "Excellent"
    elif score >= 75:
        grade_ar, grade_en = "جيد", "Good"
    elif score >= 60:
        grade_ar, grade_en = "مقبول", "Fair"
    else:
        grade_ar, grade_en = "ضعيف — محتاج مراجعة", "Weak — needs review"

    return {
        "score": score,
        "grade": grade_ar if lang == "ar" else grade_en,
        "deductions": deductions,
        "total_points": round(total_points, 1),
    }


def profile_facts(frame: pd.DataFrame) -> dict:
    numeric = frame.select_dtypes(include=[np.number])
    return {
        "rows": int(len(frame)),
        "columns": int(frame.shape[1]),
        "numeric_columns": int(numeric.shape[1]),
        "date_columns": int(sum(1 for c in frame.columns if pd.api.types.is_datetime64_any_dtype(frame[c]))),
        "text_columns": int(sum(1 for c in frame.columns if frame[c].dtype == object)),
        "memory_kb": round(frame.memory_usage(deep=True).sum() / 1024, 1),
    }
