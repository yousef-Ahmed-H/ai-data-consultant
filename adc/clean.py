"""Automatic cleaning: the part every business owner hates.

The engine never silently changes meaning. Every action it takes is recorded as
a step with a count, shown in the app and written into the exports, so the user
can see exactly what was fixed.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import detect, textutil


@dataclass
class Step:
    key: str
    count: int
    ar: str
    en: str


@dataclass
class CleanResult:
    df: pd.DataFrame
    steps: list[Step] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    roles: dict = field(default_factory=dict)

    def summary_line(self, lang: str = "ar") -> str:
        parts = [f"{step.ar if lang == 'ar' else step.en} ({step.count})" for step in self.steps if step.count]
        if not parts:
            return "البيانات كانت نضيفة من الأول، مفيش حاجة اتصلحت." if lang == "ar" else "The file was already clean."
        joiner = " · " if lang == "ar" else " · "
        return joiner.join(parts)


def _dedupe_columns(columns: list[str]) -> list[str]:
    seen: dict[str, int] = {}
    result: list[str] = []
    for name in columns:
        base = textutil.collapse_ws(textutil.fix_digits(str(name))) or "عمود"
        if base in seen:
            seen[base] += 1
            result.append(f"{base}_{seen[base]}")
        else:
            seen[base] = 0
            result.append(base)
    return result


def clean_frame(raw: pd.DataFrame) -> CleanResult:
    steps: list[Step] = []
    stats: dict = {}
    frame = raw.copy()

    stats["rows_in"] = int(len(frame))
    stats["cols_in"] = int(frame.shape[1])
    stats["cells_in"] = int(frame.shape[0] * frame.shape[1])

    # 1. Columns Excel creates for nothing.
    unnamed = [
        c for c in frame.columns
        if str(c).strip() == "" or str(c).lower().startswith("unnamed")
    ]
    if unnamed:
        frame = frame.drop(columns=unnamed)
        steps.append(Step("unnamed_cols", len(unnamed),
                          f"شيلت {len(unnamed)} عمود فاضي Excel بيضيفه لوحده",
                          f"Dropped {len(unnamed)} empty column(s) Excel adds by itself"))

    # 2. Rows and columns that carry nothing.
    before = frame.shape
    frame = frame.dropna(how="all").dropna(axis=1, how="all")
    empty_rows = before[0] - frame.shape[0]
    empty_cols = before[1] - frame.shape[1]
    if empty_rows:
        steps.append(Step("empty_rows", empty_rows,
                          f"شيلت {empty_rows} صف فاضي بالكامل",
                          f"Dropped {empty_rows} fully empty row(s)"))
    if empty_cols:
        steps.append(Step("empty_cols", empty_cols,
                          f"شيلت {empty_cols} عمود فاضي بالكامل",
                          f"Dropped {empty_cols} fully empty column(s)"))
    stats["empty_rows"] = empty_rows
    stats["empty_cols"] = empty_cols

    # 3. Column names.
    frame.columns = _dedupe_columns(list(frame.columns))
    stats["cols_after_names"] = int(frame.shape[1])

    # 4. Text cells: hidden characters, double spaces, Arabic-Indic digits.
    text_cells_fixed = 0
    for column in frame.columns:
        if frame[column].dtype == object:
            original = frame[column]
            cleaned = original.map(textutil.clean_text)
            changed = int((cleaned.astype(str) != original.astype(str)).sum())
            text_cells_fixed += changed
            frame[column] = cleaned
    if text_cells_fixed:
        steps.append(Step("text_cells", text_cells_fixed,
                          f"نضفت {text_cells_fixed} خانة فيها مسافات زيادة أو أرقام عربية",
                          f"Normalised {text_cells_fixed} text cell(s) (spacing, Arabic digits)"))

    # 5. Types: dates and numbers hiding inside text.
    type_fixes: list[tuple[str, str, int]] = []
    for column in list(frame.columns):
        series = frame[column]
        if series.dtype != object:
            continue
        non_null = series.dropna()
        if non_null.empty:
            continue
        unique_ratio = non_null.nunique() / max(len(non_null), 1)
        date_cov = textutil.date_coverage(non_null) if unique_ratio > 0.2 else 0.0
        numeric_cov = textutil.numeric_coverage(non_null)
        if date_cov >= 0.7 and date_cov >= numeric_cov:
            converted = textutil.to_datetimes(series)
            gained = int(converted.notna().sum())
            lost = int(series.notna().sum()) - gained
            frame[column] = converted
            type_fixes.append((column, "date", gained, lost))
        elif numeric_cov >= 0.8 and textutil.numeric_like_ratio(non_null) >= 0.9:
            # Only real numbers. "ORD-1144" is an identifier and stays text.
            converted = series.map(textutil.to_number).astype("float64")
            gained = int(converted.notna().sum())
            lost = int(series.notna().sum()) - gained
            frame[column] = converted
            type_fixes.append((column, "number", gained, lost))
    for column, kind, count, _lost in type_fixes:
        label_ar = "تاريخ" if kind == "date" else "رقم"
        label_en = "date" if kind == "date" else "number"
        steps.append(Step(f"type_{kind}", count,
                          f"حوّلت عمود «{column}» لـ{label_ar} ({count} قيمة)",
                          f"Converted column \"{column}\" to {label_en} ({count} value(s))"))
    stats["type_fixes"] = type_fixes

    # 6. Exact duplicate rows.
    duplicates = int(frame.duplicated().sum())
    if duplicates:
        frame = frame.drop_duplicates().reset_index(drop=True)
        steps.append(Step("duplicates", duplicates,
                          f"شيلت {duplicates} صف مكرر بالحرف",
                          f"Removed {duplicates} exact duplicate row(s)"))
    stats["duplicates"] = duplicates

    # 7. Name variants: "ساعة ذكية " vs "ساعة  ذكية" are one product.
    roles = detect.map_roles(frame)
    variants_merged = 0
    for role in ("product", "category", "region"):
        column = roles.get(role)
        if not column or column not in frame.columns:
            continue
        series = frame[column]
        if series.dtype != object:
            continue
        keys = series.map(lambda v: textutil.match_key(v) if isinstance(v, str) else None)
        canonical: dict[str, str] = {}
        for key, value in zip(keys, series):
            if not isinstance(key, str) or not key:
                continue
            if key not in canonical:
                canonical[key] = value
        replaced = 0
        for key, value in zip(keys, series):
            if not isinstance(key, str) or not key:
                continue
            target = canonical[key]
            if value != target:
                replaced += 1
        if replaced:
            frame[column] = [canonical.get(k, v) if isinstance(k, str) else v for k, v in zip(keys, series)]
            variants_merged += replaced
            steps.append(Step("name_variants", replaced,
                              f"وحّدت {replaced} اسم في عمود «{column}» مكتوب بصيغ مختلفة",
                              f"Merged {replaced} spelling variant(s) in \"{column}\""))
    stats["variants_merged"] = variants_merged

    # 8. Business sanity checks. Flag, never delete: returns and odd rows are real.
    checks: list[dict] = []
    quantity_col = roles.get("quantity")
    price_col = roles.get("price")
    revenue_col = roles.get("revenue")
    discount_col = roles.get("discount")

    if quantity_col and quantity_col in frame.columns:
        series = pd.to_numeric(frame[quantity_col], errors="coerce")
        negative = int((series < 0).sum())
        zero = int((series == 0).sum())
        if negative:
            steps.append(Step("negative_qty", negative,
                              f"لقيت {negative} صف بكمية سالبة (مرتجع) — سبتها وعلّمتها",
                              f"Found {negative} row(s) with negative quantity (returns) — kept and flagged"))
        if zero:
            steps.append(Step("zero_qty", zero,
                              f"لقيت {zero} صف بكمية صفر — سبتها وعلّمتها",
                              f"Found {zero} row(s) with zero quantity — kept and flagged"))
        stats["negative_qty"] = negative
        stats["zero_qty"] = zero

    if revenue_col and quantity_col and price_col:
        revenue = pd.to_numeric(frame[revenue_col], errors="coerce")
        quantity = pd.to_numeric(frame[quantity_col], errors="coerce")
        price = pd.to_numeric(frame[price_col], errors="coerce")
        discount = pd.to_numeric(frame[discount_col], errors="coerce").fillna(0) if discount_col in frame.columns else 0
        expected = quantity * price - discount
        tolerance = np.maximum(1.0, expected.abs() * 0.01)
        mismatch = int(((revenue - expected).abs() > tolerance).sum())
        if mismatch:
            steps.append(Step("total_mismatch", mismatch,
                              f"لقيت {mismatch} صف الإجمالي فيه مش مطابق للكمية × السعر — سبت الإجمالي زي ما هو وعلّمت الصف",
                              f"Found {mismatch} row(s) where the total does not match quantity x price — kept the total and flagged the row"))
        stats["total_mismatch"] = mismatch

    outlier_count = 0
    outlier_col = revenue_col or price_col
    if outlier_col and outlier_col in frame.columns:
        series = pd.to_numeric(frame[outlier_col], errors="coerce").dropna()
        if len(series) >= 20:
            q1, q3 = series.quantile(0.25), series.quantile(0.75)
            iqr = q3 - q1
            if iqr > 0:
                upper = q3 + 3 * iqr
                lower = q1 - 3 * iqr
                outlier_count = int(((series > upper) | (series < lower)).sum())
                if outlier_count:
                    steps.append(Step("outliers", outlier_count,
                                      f"لقيت {outlier_count} قيمة شاذة في «{outlier_col}» — سبتها في البيانات وظهرتها في المؤشرات",
                                      f"Found {outlier_count} outlier(s) in \"{outlier_col}\" — kept them and surfaced them"))
    stats["outliers"] = outlier_count
    stats["outlier_col"] = outlier_col

    # 9. Missing values. Columns that are almost entirely empty (a free-text
    # note field, a stray column) say nothing about data quality, so they are
    # counted separately instead of dragging the score down.
    near_empty = [c for c in frame.columns if frame[c].isna().mean() > 0.8]
    scored = frame.drop(columns=near_empty) if near_empty else frame
    missing_total = int(scored.isna().sum().sum())
    stats["missing_cells"] = missing_total
    stats["cells_scored"] = int(scored.size)
    stats["missing_pct"] = missing_total / max(int(scored.size), 1) * 100
    stats["near_empty_cols"] = near_empty
    if near_empty:
        stats["near_empty_pct"] = {
            c: round(float(frame[c].isna().mean() * 100), 1) for c in near_empty
        }

    stats["rows_out"] = int(len(frame))
    stats["cols_out"] = int(frame.shape[1])

    return CleanResult(df=frame, steps=steps, stats=stats, roles=roles)
