"""KPI engine: the numbers behind every sentence the app writes.

Nothing here invents a value. If a column is missing, the KPI is None and the
summary simply does not claim it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import detect


@dataclass
class Kpis:
    roles: dict
    business_key: str = "generic"
    business_confidence: float = 0.0

    rows: int = 0
    date_min: pd.Timestamp | None = None
    date_max: pd.Timestamp | None = None
    span_days: int = 0

    revenue_total: float | None = None
    orders: int | None = None
    aov: float | None = None
    units: float | None = None
    margin_pct: float | None = None

    period_ar: str = ""
    period_en: str = ""
    curr_revenue: float | None = None
    prev_revenue: float | None = None
    revenue_growth: float | None = None
    curr_orders: float | None = None
    prev_orders: float | None = None
    order_growth: float | None = None
    curr_aov: float | None = None
    prev_aov: float | None = None
    aov_growth: float | None = None

    monthly: pd.DataFrame | None = None
    trend_freq: str = "MS"
    trend_growth: float | None = None
    best_month: tuple[str, float] | None = None
    worst_month: tuple[str, float] | None = None

    top_products: pd.DataFrame | None = None
    worst_products: pd.DataFrame | None = None
    top_customers: pd.DataFrame | None = None
    regions: pd.DataFrame | None = None
    categories: pd.DataFrame | None = None

    product_concentration: float | None = None
    customer_concentration: float | None = None
    repeat_rate: float | None = None
    customers_count: int | None = None
    top_region: tuple[str, float] | None = None
    fast_growers: pd.DataFrame | None = None

    outliers: int = 0
    extra: dict = field(default_factory=dict)


def _revenue_series(frame: pd.DataFrame, roles: dict) -> pd.Series | None:
    if "revenue" in roles:
        return pd.to_numeric(frame[roles["revenue"]], errors="coerce")
    if roles.get("_derived_revenue"):
        quantity = pd.to_numeric(frame[roles["quantity"]], errors="coerce")
        price = pd.to_numeric(frame[roles["price"]], errors="coerce")
        return quantity * price
    return None


def _period_windows(dates: pd.Series) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp, pd.Timestamp] | None:
    clean = dates.dropna()
    if clean.empty:
        return None
    end = clean.max().normalize()
    start = clean.min().normalize()
    span = (end - start).days
    if span >= 90:
        curr_end = end + pd.Timedelta(days=1)
        curr_start = end - pd.Timedelta(days=29)
        prev_end = curr_start
        prev_start = prev_end - pd.Timedelta(days=30)
        return prev_start, prev_end, curr_start, curr_end
    if span >= 20:
        middle = start + pd.Timedelta(days=span // 2)
        return start, middle, middle, end + pd.Timedelta(days=1)
    return None


def compute(frame: pd.DataFrame, roles: dict, business_key: str, confidence: float) -> Kpis:
    kpis = Kpis(roles=dict(roles), business_key=business_key, business_confidence=confidence)
    kpis.rows = int(len(frame))
    revenue = _revenue_series(frame, roles)
    if revenue is not None:
        kpis.revenue_total = float(np.nansum(revenue.to_numpy()))
    else:
        kpis.revenue_total = None

    date_col = roles.get("date")
    if date_col and date_col in frame.columns:
        dates = pd.to_datetime(frame[date_col], errors="coerce")
        valid = dates.dropna()
        if not valid.empty:
            kpis.date_min = valid.min()
            kpis.date_max = valid.max()
            kpis.span_days = int((kpis.date_max - kpis.date_min).days)
    else:
        dates = pd.Series(pd.NaT, index=frame.index)

    # Orders: distinct order ids when the file has them, otherwise rows.
    if "order" in roles and roles["order"] in frame.columns:
        kpis.orders = int(frame[roles["order"]].dropna().nunique())
    else:
        kpis.orders = int(len(frame))
    if kpis.revenue_total is not None and kpis.orders:
        kpis.aov = kpis.revenue_total / kpis.orders

    if "quantity" in roles and roles["quantity"] in frame.columns:
        kpis.units = float(np.nansum(pd.to_numeric(frame[roles["quantity"]], errors="coerce").to_numpy()))

    if "cost" in roles and roles["cost"] in frame.columns and kpis.revenue_total:
        cost = float(np.nansum(pd.to_numeric(frame[roles["cost"]], errors="coerce").to_numpy()))
        kpis.margin_pct = (kpis.revenue_total - cost) / kpis.revenue_total * 100

    # ---- period over period -------------------------------------------------
    windows = _period_windows(dates) if date_col else None
    if windows and revenue is not None:
        prev_start, prev_end, curr_start, curr_end = windows
        curr_mask = (dates >= curr_start) & (dates < curr_end)
        prev_mask = (dates >= prev_start) & (dates < prev_end)
        days = (curr_end - curr_start).days
        kpis.period_ar = f"آخر {days} يوم مقابل الـ{days} يوم اللي قبلهم"
        kpis.period_en = f"last {days} days vs the {days} days before"
        kpis.curr_revenue = float(np.nansum(revenue[curr_mask].to_numpy()))
        kpis.prev_revenue = float(np.nansum(revenue[prev_mask].to_numpy()))
        if kpis.prev_revenue:
            kpis.revenue_growth = (kpis.curr_revenue - kpis.prev_revenue) / abs(kpis.prev_revenue) * 100
        if "order" in roles and roles["order"] in frame.columns:
            kpis.curr_orders = float(frame.loc[curr_mask, roles["order"]].nunique())
            kpis.prev_orders = float(frame.loc[prev_mask, roles["order"]].nunique())
        else:
            kpis.curr_orders = float(curr_mask.sum())
            kpis.prev_orders = float(prev_mask.sum())
        if kpis.prev_orders:
            kpis.order_growth = (kpis.curr_orders - kpis.prev_orders) / kpis.prev_orders * 100
        if kpis.curr_orders:
            kpis.curr_aov = kpis.curr_revenue / kpis.curr_orders
        if kpis.prev_orders:
            kpis.prev_aov = kpis.prev_revenue / kpis.prev_orders
        if kpis.prev_aov:
            kpis.aov_growth = (kpis.curr_aov - kpis.prev_aov) / kpis.prev_aov * 100

    # ---- trend --------------------------------------------------------------
    if date_col and revenue is not None and kpis.span_days > 0:
        kpis.trend_freq = "MS" if kpis.span_days >= 75 else "D"
        trend = (
            pd.DataFrame({"date": dates, "revenue": revenue})
            .dropna(subset=["date"])
            .groupby(pd.Grouper(key="date", freq=kpis.trend_freq))
            .agg(revenue=("revenue", "sum"), orders=("revenue", "size"))
            .reset_index()
        )
        trend = trend[trend["revenue"].notna()]
        kpis.monthly = trend
        if len(trend) >= 2:
            last = trend["revenue"].iloc[-1]
            before = trend["revenue"].iloc[:-1].mean()
            if before:
                kpis.trend_growth = (last - before) / abs(before) * 100
        if len(trend):
            best_idx = trend["revenue"].idxmax()
            worst_idx = trend["revenue"].idxmin()
            kpis.best_month = (trend.loc[best_idx, "date"], float(trend.loc[best_idx, "revenue"]))
            kpis.worst_month = (trend.loc[worst_idx, "date"], float(trend.loc[worst_idx, "revenue"]))

    # ---- product / customer / region ---------------------------------------
    product_col = roles.get("product")
    if product_col and product_col in frame.columns and revenue is not None:
        grouped = (
            pd.DataFrame({"name": frame[product_col], "revenue": revenue, "date": dates})
            .dropna(subset=["name"])
            .groupby("name")
            .agg(revenue=("revenue", "sum"), orders=("revenue", "size"))
            .sort_values("revenue", ascending=False)
        )
        total = grouped["revenue"].sum()
        grouped["share"] = grouped["revenue"] / total * 100 if total else 0.0
        kpis.top_products = grouped.head(8).reset_index()
        if total:
            kpis.product_concentration = float(grouped["revenue"].iloc[0] / total * 100)
        low = grouped[grouped["orders"] >= 2].sort_values("revenue", ascending=True)
        if low.empty:
            low = grouped.sort_values("revenue", ascending=True)
        kpis.worst_products = low.head(3).reset_index()

        # Growth per product: second half of the timeline vs first half.
        if kpis.date_min is not None and kpis.span_days >= 60:
            middle = kpis.date_min + pd.Timedelta(days=kpis.span_days // 2)
            half = pd.DataFrame({"name": frame[product_col], "revenue": revenue, "date": dates}).dropna(subset=["name", "date"])
            first = half[half["date"] < middle].groupby("name")["revenue"].sum()
            second = half[half["date"] >= middle].groupby("name")["revenue"].sum()
            joined = pd.concat([first.rename("first"), second.rename("second")], axis=1).fillna(0.0)
            joined = joined[joined["second"] >= joined["second"].quantile(0.5)]
            joined = joined[joined["first"] > 0]
            if not joined.empty:
                joined["growth"] = (joined["second"] - joined["first"]) / joined["first"] * 100
                kpis.fast_growers = joined.sort_values("growth", ascending=False).head(3).reset_index()

    customer_col = roles.get("customer")
    if customer_col and customer_col in frame.columns and revenue is not None:
        grouped = (
            pd.DataFrame({"name": frame[customer_col], "revenue": revenue})
            .dropna(subset=["name"])
            .groupby("name")
            .agg(revenue=("revenue", "sum"), orders=("revenue", "size"))
            .sort_values("revenue", ascending=False)
        )
        if len(grouped):
            kpis.customers_count = int(len(grouped))
            total = grouped["revenue"].sum()
            if total:
                kpis.customer_concentration = float(grouped["revenue"].iloc[0] / total * 100)
            kpis.repeat_rate = float((grouped["orders"] >= 2).sum() / len(grouped) * 100)
            kpis.top_customers = grouped.head(5).reset_index()

    region_col = roles.get("region")
    if region_col and region_col in frame.columns and revenue is not None:
        grouped = (
            pd.DataFrame({"name": frame[region_col], "revenue": revenue})
            .dropna(subset=["name"])
            .groupby("name")
            .agg(revenue=("revenue", "sum"), orders=("revenue", "size"))
            .sort_values("revenue", ascending=False)
        )
        if len(grouped):
            kpis.regions = grouped.reset_index()
            total = grouped["revenue"].sum()
            if total:
                kpis.top_region = (str(grouped.index[0]), float(grouped["revenue"].iloc[0] / total * 100))

    category_col = roles.get("category")
    if category_col and category_col in frame.columns and revenue is not None:
        grouped = (
            pd.DataFrame({"name": frame[category_col], "revenue": revenue})
            .dropna(subset=["name"])
            .groupby("name")
            .agg(revenue=("revenue", "sum"), orders=("revenue", "size"))
            .sort_values("revenue", ascending=False)
        )
        if len(grouped):
            kpis.categories = grouped.reset_index()

    return kpis


def kpi_rows(kpis: Kpis, lang: str = "ar") -> list[dict]:
    """The KPI cards, in display order, with an honest 'not available' state."""
    from .textutil import human_money, human_number, human_pct

    rows = []
    rows.append({
        "key": "revenue",
        "label": "الإيراد" if lang == "ar" else "Revenue",
        "value": human_money(kpis.revenue_total, lang) if kpis.revenue_total is not None else "—",
        "delta": kpis.revenue_growth,
        "hint": "إجمالي عمود الإيراد" if lang == "ar" else "Sum of the revenue column",
    })
    rows.append({
        "key": "orders",
        "label": "الطلبات" if lang == "ar" else "Orders",
        "value": human_number(kpis.orders, lang),
        "delta": kpis.order_growth,
        "hint": "أرقام طلبات مختلفة" if lang == "ar" else "Distinct order IDs",
    })
    rows.append({
        "key": "aov",
        "label": "متوسط قيمة الطلب" if lang == "ar" else "Average order value",
        "value": human_money(kpis.aov, lang, 0) if kpis.aov is not None else "—",
        "delta": kpis.aov_growth,
        "hint": "الإيراد ÷ الطلبات" if lang == "ar" else "Revenue / orders",
    })
    if kpis.units is not None:
        rows.append({
            "key": "units",
            "label": "الوحدات المباعة" if lang == "ar" else "Units sold",
            "value": human_number(kpis.units, lang),
            "delta": None,
            "hint": "مجموع الكميات" if lang == "ar" else "Sum of quantities",
        })
    if kpis.margin_pct is not None:
        rows.append({
            "key": "margin",
            "label": "هامش الربح" if lang == "ar" else "Gross margin",
            "value": human_pct(kpis.margin_pct),
            "delta": None,
            "hint": "(الإيراد - التكلفة) ÷ الإيراد" if lang == "ar" else "(Revenue - cost) / revenue",
        })
    if kpis.customers_count is not None:
        rows.append({
            "key": "customers",
            "label": "عملاء" if lang == "ar" else "Customers",
            "value": human_number(kpis.customers_count, lang),
            "delta": None,
            "hint": "عدد العملاء المختلفين" if lang == "ar" else "Distinct customers",
        })
    return rows
