"""Anomaly detection: what is odd, where, and in plain words why.

Every flag carries the number behind it and the value we expected instead. The
thresholds are stated in the code (not tuned per file) and nothing is flagged
without a comparison that a shop owner can check by hand.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import forecast as forecast_mod
from .textutil import human_money, human_number

SPIKE = 1.8          # a day this many times its usual level is a spike
DROP = 0.5           # below half its usual level is a drop
MISMATCH_PCT = 0.01  # a line whose total disagrees with qty*price by 1%+
PRICE_FACTOR = 3.0   # a line priced 3x its product's usual price
ENTITY_DROP = 0.4    # an entity losing 40%+ of its recent revenue


@dataclass
class Anomaly:
    level: str
    title: str
    detail: str
    severity: float = 0.0
    when: str = ""
    count: int = 1
    examples: list = field(default_factory=list)


def _date_label(value, lang: str) -> str:
    months_ar = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو",
                 "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
    try:
        stamp = pd.Timestamp(value)
    except Exception:
        return str(value)
    if lang == "ar":
        return f"{stamp.day} {months_ar[stamp.month - 1]} {stamp.year}"
    return stamp.strftime("%d %b %Y")


def _day_anomalies(frame: pd.DataFrame, roles: dict, lang: str) -> list[Anomaly]:
    series = forecast_mod._daily_series(frame, roles, "revenue")
    if series is None or len(series) < 21:
        return []
    series = series.sort_index()
    # Compare each day with the same weekday around it, so a weekend does not
    # look like a spike and a Tuesday does not look like a crash.
    values = series.to_numpy(dtype="float64")
    dates = pd.DatetimeIndex(series.index)
    expected = np.full(len(values), np.nan)
    for position in range(len(values)):
        same = [
            values[other]
            for other in range(max(0, position - 28), min(len(values), position + 29))
            if other != position and dates[other].weekday() == dates[position].weekday()
        ]
        if len(same) >= 4:
            expected[position] = float(np.median(same))
    floor = float(np.mean(values)) * 0.25
    found: list[Anomaly] = []
    for position, stamp in enumerate(dates):
        actual = float(values[position])
        usual = expected[position]
        if not np.isfinite(usual) or usual <= 0:
            continue
        ratio = actual / usual
        if abs(actual - usual) < floor:
            continue
        if ratio >= SPIKE or ratio <= DROP:
            if lang == "ar":
                title = "قفزة في يوم واحد" if ratio >= SPIKE else "يوم نازل بشكل غير طبيعي"
                detail = (
                    f"إيراد {_date_label(stamp, lang)} كان {human_money(actual, lang)}، "
                    f"والمعتاد في نفس اليوم من الأسبوع حوالي {human_money(usual, lang)} "
                    f"({human_number(ratio, lang, 1)}× المعتاد)."
                )
            else:
                title = "One-day spike" if ratio >= SPIKE else "Unusually weak day"
                detail = (
                    f"Revenue on {_date_label(stamp, lang)} was {human_money(actual, lang)} against a usual "
                    f"{human_money(usual, lang)} for that weekday ({human_number(ratio, lang, 1)}x normal)."
                )
            found.append(
                Anomaly(level="day", title=title, detail=detail,
                        severity=abs(actual - usual), when=str(stamp.date()))
            )
    found.sort(key=lambda item: item.severity, reverse=True)
    return found[:5]


def _value_anomalies(frame: pd.DataFrame, roles: dict, lang: str) -> list[Anomaly]:
    found: list[Anomaly] = []
    quantity = roles.get("quantity")
    price = roles.get("price")
    revenue = roles.get("revenue")
    discount = roles.get("discount")
    product = roles.get("product")

    if quantity and quantity in frame.columns:
        qty = pd.to_numeric(frame[quantity], errors="coerce")
        bad = frame[(qty <= 0) & qty.notna()]
        if len(bad):
            money = 0.0
            if revenue and revenue in frame.columns:
                money = float(pd.to_numeric(bad[revenue], errors="coerce").abs().sum())
            detail = (
                f"{human_number(len(bad), lang)} صف بكمية صفر أو أقل (رجوع أو خطأ إدخال)، "
                f"وقيمتهم {human_money(money, lang)}. لازم تتشال أو تتعامل كمرتجع قبل أي تحليل."
                if lang == "ar" else
                f"{human_number(len(bad), lang)} rows carry zero or negative quantity (a return or a keying error) "
                f"worth {human_money(money, lang)}. They should be excluded or treated as returns."
            )
            found.append(Anomaly(level="transaction", title="كميات صفر أو سالبة" if lang == "ar" else "Zero or negative quantities",
                                 detail=detail, severity=money, count=len(bad)))

    if price and price in frame.columns:
        price_series = pd.to_numeric(frame[price], errors="coerce")
        bad = frame[(price_series <= 0) & price_series.notna()]
        if len(bad):
            found.append(Anomaly(
                level="transaction",
                title="سعر صفر" if lang == "ar" else "Zero price",
                detail=(f"{human_number(len(bad), lang)} صف بسعر وحدة صفر — يعني بضاعة خرجت ببلاش أو خانة فاضية."
                        if lang == "ar" else
                        f"{human_number(len(bad), lang)} rows have a zero unit price: goods left for free or an empty cell."),
                severity=float(len(bad)), count=len(bad)))

    if discount and discount in frame.columns and price and quantity in frame.columns:
        qty = pd.to_numeric(frame[quantity], errors="coerce")
        unit = pd.to_numeric(frame[price], errors="coerce")
        disc = pd.to_numeric(frame[discount], errors="coerce").fillna(0.0)
        over = frame[disc > (qty * unit)]
        if len(over):
            found.append(Anomaly(
                level="transaction",
                title="خصم أكبر من قيمة الطلب" if lang == "ar" else "Discount larger than the line value",
                detail=(f"{human_number(len(over), lang)} صف الخصم فيه أكبر من (الكمية × السعر) — مستحيل حسابياً."
                        if lang == "ar" else
                        f"{human_number(len(over), lang)} rows have a discount larger than quantity x price, which cannot be right."),
                severity=float(len(over)), count=len(over)))

    if revenue and revenue in frame.columns and price and quantity in frame.columns:
        qty = pd.to_numeric(frame[quantity], errors="coerce")
        unit = pd.to_numeric(frame[price], errors="coerce")
        disc = pd.to_numeric(frame[discount], errors="coerce").fillna(0.0) if discount else 0.0
        total = pd.to_numeric(frame[revenue], errors="coerce")
        expected = qty * unit - disc
        gap = (total - expected).abs()
        mask = gap > np.maximum(5.0, expected.abs() * MISMATCH_PCT)
        bad = frame[mask.fillna(False)]
        if len(bad):
            money = float(gap[mask.fillna(False)].sum())
            found.append(Anomaly(
                level="transaction",
                title="إجمالي مش مطابق للحساب" if lang == "ar" else "Totals that do not match",
                detail=(f"{human_number(len(bad), lang)} صف الإجمالي فيه مش مطابق لـ(الكمية × السعر − الخصم)، "
                        f"والفرق الكلي {human_money(money, lang)}. ده بيأثر على الإيراد والهامش."
                        if lang == "ar" else
                        f"{human_number(len(bad), lang)} rows have a total that disagrees with quantity x price minus discount, "
                        f"a gap of {human_money(money, lang)} that distorts revenue and margin."),
                severity=money, count=len(bad)))

    if price and price in frame.columns and product and product in frame.columns:
        unit = pd.to_numeric(frame[price], errors="coerce")
        median = unit.groupby(frame[product]).transform("median")
        mask = (unit > median * PRICE_FACTOR) & median.notna() & (unit > 0)
        bad = frame[mask.fillna(False)]
        if len(bad):
            examples = list(dict.fromkeys(bad[product].astype(str).head(3)))
            found.append(Anomaly(
                level="transaction",
                title="أسعار شاذة لمنتج" if lang == "ar" else "Outlier prices for a product",
                detail=(f"{human_number(len(bad), lang)} صف سعره أعلى من {PRICE_FACTOR:.0f} أضعاف سعر المنتج المعتاد "
                        f"(مثال: {'، '.join(examples)}). يا إما خطأ إدخال يا إما نسخة مختلفة من المنتج."
                        if lang == "ar" else
                        f"{human_number(len(bad), lang)} rows are priced over {PRICE_FACTOR:.0f}x the product's usual price "
                        f"(for example: {', '.join(examples)}). Either a keying error or a different variant."),
                severity=float(len(bad)), count=len(bad), examples=examples))

    date_col = roles.get("date")
    if date_col and date_col in frame.columns:
        dates = pd.to_datetime(frame[date_col], errors="coerce")
        future = frame[dates > pd.Timestamp.now().normalize() + pd.Timedelta(days=1)]
        if len(future):
            found.append(Anomaly(
                level="transaction",
                title="تواريخ في المستقبل" if lang == "ar" else "Dates in the future",
                detail=(f"{human_number(len(future), lang)} صف تاريخه بعد النهاردة — غالباً سنة غلط في الإدخال."
                        if lang == "ar" else
                        f"{human_number(len(future), lang)} rows are dated after today, usually a mistyped year."),
                severity=float(len(future)), count=len(future)))
    return found


def _entity_shift(frame: pd.DataFrame, roles: dict, role: str, label: str, label_en: str, lang: str) -> list[Anomaly]:
    column = roles.get(role)
    date_col = roles.get("date")
    if not column or column not in frame.columns or not date_col:
        return []
    dates = pd.to_datetime(frame[date_col], errors="coerce")
    if "revenue" in roles and roles["revenue"] in frame.columns:
        value = pd.to_numeric(frame[roles["revenue"]], errors="coerce")
    elif roles.get("_derived_revenue"):
        value = pd.to_numeric(frame[roles["quantity"]], errors="coerce") * pd.to_numeric(frame[roles["price"]], errors="coerce")
    else:
        return []
    table = pd.DataFrame({"entity": frame[column].astype(str), "d": dates, "v": value}).dropna(subset=["d"])
    if table.empty:
        return []
    end = table["d"].max().normalize()
    recent = table[table["d"] > end - pd.Timedelta(days=30)].groupby("entity")["v"].sum()
    prior = table[(table["d"] <= end - pd.Timedelta(days=30)) & (table["d"] > end - pd.Timedelta(days=60))].groupby("entity")["v"].sum()
    total = float(table["v"].sum())
    found: list[Anomaly] = []
    for name, before in prior.items():
        if before < total * 0.01:
            continue
        after = float(recent.get(name, 0.0))
        change = (after - before) / before if before else 0.0
        if change <= -ENTITY_DROP:
            severity = before - after
            if lang == "ar":
                detail = (f"«{name}» كان بيعمل {human_money(before, lang)} في الشهر اللي فات، "
                          f"وبقى {human_money(after, lang)} في آخر 30 يوم ({human_number(change * 100, lang, 0)}%).")
                title = f"{label} نازل"
            else:
                detail = (f"{name} did {human_money(before, lang)} the month before last and "
                          f"{human_money(after, lang)} in the last 30 days ({human_number(change * 100, lang, 0)}%).")
                title = f"{label_en} falling"
            found.append(Anomaly(level=role, title=title, detail=detail, severity=severity))
    found.sort(key=lambda item: item.severity, reverse=True)
    return found[:3]


def _concentration(frame: pd.DataFrame, roles: dict, lang: str) -> list[Anomaly]:
    column = roles.get("region")
    if not column or column not in frame.columns:
        return []
    if "revenue" in roles and roles["revenue"] in frame.columns:
        value = pd.to_numeric(frame[roles["revenue"]], errors="coerce")
    elif roles.get("_derived_revenue"):
        value = pd.to_numeric(frame[roles["quantity"]], errors="coerce") * pd.to_numeric(frame[roles["price"]], errors="coerce")
    else:
        return []
    grouped = pd.DataFrame({"entity": frame[column].astype(str), "v": value}).dropna()
    totals = grouped.groupby("entity")["v"].sum().sort_values(ascending=False)
    if totals.empty or totals.sum() <= 0:
        return []
    share = float(totals.iloc[0] / totals.sum())
    if share >= 0.5:
        name = str(totals.index[0])
        if lang == "ar":
            detail = (f"«{name}» لوحدها {human_number(share * 100, lang, 1)}% من الإيراد "
                      f"({human_money(totals.iloc[0], lang)}). أي تعثر فيها بيوقف نص الشغل.")
            title = "اعتماد على محافظة واحدة"
        else:
            detail = (f"{name} alone is {human_number(share * 100, lang, 1)}% of revenue "
                      f"({human_money(totals.iloc[0], lang)}), so trouble there stops half the business.")
            title = "Dependence on one region"
        return [Anomaly(level="region", title=title, detail=detail, severity=float(totals.iloc[0]))]
    return []


def detect(frame: pd.DataFrame, roles: dict, lang: str = "ar") -> list[Anomaly]:
    found: list[Anomaly] = []
    found += _day_anomalies(frame, roles, lang)
    found += _value_anomalies(frame, roles, lang)
    found += _entity_shift(frame, roles, "product", "منتج" if lang == "ar" else "Product", "Product", lang)
    found += _entity_shift(frame, roles, "region", "محافظة" if lang == "ar" else "Region", "Region", lang)
    found += _concentration(frame, roles, lang)
    found.sort(key=lambda item: item.severity, reverse=True)
    return found
