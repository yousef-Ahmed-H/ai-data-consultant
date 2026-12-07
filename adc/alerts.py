"""Smart alerts: the short list of things a shop owner must act on now.

Each alert is ranked by how much money is behind it, carries the number it came
from, and says what to do. Rules are fixed and readable; no alert fires without
a computed figure.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from . import forecast as forecast_mod
from .textutil import human_money, human_number, human_pct


@dataclass
class Alert:
    title: str
    detail: str
    action: str
    severity: float
    kind: str = "money"


def _window_totals(frame: pd.DataFrame, roles: dict) -> dict:
    out = {"revenue": 0.0, "cost": 0.0, "orders": 0, "units": 0.0, "margin": None}
    if "revenue" in roles and roles["revenue"] in frame.columns:
        out["revenue"] = float(pd.to_numeric(frame[roles["revenue"]], errors="coerce").sum())
    elif roles.get("_derived_revenue"):
        out["revenue"] = float(
            (pd.to_numeric(frame[roles["quantity"]], errors="coerce")
             * pd.to_numeric(frame[roles["price"]], errors="coerce")).sum()
        )
    if "cost" in roles and roles["cost"] in frame.columns:
        out["cost"] = float(pd.to_numeric(frame[roles["cost"]], errors="coerce").sum())
        if out["revenue"] > 0:
            out["margin"] = (out["revenue"] - out["cost"]) / out["revenue"] * 100
    if "order" in roles and roles["order"] in frame.columns:
        out["orders"] = int(frame[roles["order"]].nunique())
    if "quantity" in roles and roles["quantity"] in frame.columns:
        out["units"] = float(pd.to_numeric(frame[roles["quantity"]], errors="coerce").sum())
    return out


def _recent(frame: pd.DataFrame, roles: dict, days: int = 30) -> pd.DataFrame:
    date_col = roles.get("date")
    if not date_col or date_col not in frame.columns:
        return frame
    dates = pd.to_datetime(frame[date_col], errors="coerce")
    end = dates.max()
    if pd.isna(end):
        return frame
    return frame[dates > end - pd.Timedelta(days=days)]


def build(frame: pd.DataFrame, roles: dict, kpis, anomalies: list, forecast, quality: dict, lang: str = "ar") -> list[Alert]:
    alerts: list[Alert] = []
    recent = _recent(frame, roles)
    totals = _window_totals(recent, roles)
    ar = lang == "ar"

    # 1. Money sitting in broken rows
    for anomaly in anomalies:
        if anomaly.level == "transaction" and anomaly.severity > 500:
            alerts.append(Alert(
                title=anomaly.title,
                detail=anomaly.detail,
                action=("نضّف الصفوف دي قبل أي قرار مبني على الأرقام." if ar
                        else "Clean these rows before any decision built on the numbers."),
                severity=anomaly.severity,
            ))

    # 2. Margin
    if totals["margin"] is not None and totals["margin"] < 20:
        profit = totals["revenue"] - totals["cost"]
        alerts.append(Alert(
            title="الهامش ضعيف" if ar else "Thin margin",
            detail=(f"الهامش في آخر 30 يوم {human_pct(totals['margin'])} بس: من {human_money(totals['revenue'], lang)} "
                    f"إيراد فاضل {human_money(profit, lang)} بعد التكلفة."
                    if ar else
                    f"Margin over the last 30 days is only {human_pct(totals['margin'])}: "
                    f"{human_money(profit, lang)} left from {human_money(totals['revenue'], lang)} of revenue."),
            action=("راجع أسعار أو تكلفة أكتر منتج مبيعاً، أو ارفع سعر الأصناف اللي هامشها أقل من 15%." if ar
                    else "Review prices or costs on your best seller, or raise prices on lines under 15% margin."),
            severity=totals["revenue"] * 0.05,
            kind="margin",
        ))

    # 3. Growth direction
    if kpis is not None and kpis.revenue_growth is not None and kpis.revenue_growth < -5:
        alerts.append(Alert(
            title="الإيراد نازل" if ar else "Revenue is falling",
            detail=(f"آخر 30 يوم {human_money(kpis.curr_revenue, lang)} مقابل {human_money(kpis.prev_revenue, lang)} "
                    f"في الـ30 يوم اللي قبلهم ({human_pct(kpis.revenue_growth)})."
                    if ar else
                    f"The last 30 days made {human_money(kpis.curr_revenue, lang)} against "
                    f"{human_money(kpis.prev_revenue, lang)} the 30 days before ({human_pct(kpis.revenue_growth)})."),
            action=("بص على المنتجات والمحافظات اللي نزلت في تبويب الشذوذ، وابدأ بأكبر نزول." if ar
                    else "Check the products and regions that dropped in the anomalies tab and start with the biggest."),
            severity=abs((kpis.prev_revenue or 0) - (kpis.curr_revenue or 0)),
            kind="growth",
        ))

    # 4. Concentration
    if kpis is not None and kpis.product_concentration is not None and kpis.product_concentration >= 0.3:
        top = kpis.top_products.iloc[0] if kpis.top_products is not None and len(kpis.top_products) else None
        name = str(top.iloc[0]) if top is not None else ""
        alerts.append(Alert(
            title="الاعتماد على منتج واحد" if ar else "Dependence on one product",
            detail=(f"«{name}» لوحده {human_pct(kpis.product_concentration)} من الإيراد. "
                    f"لو وقف أو نزل سعره، النص بيقع معاه."
                    if ar else
                    f"{name} alone is {human_pct(kpis.product_concentration)} of revenue. "
                    f"If it stalls or gets discounted, half the business goes with it."),
            action=("حدّد 2-3 منتجات تانية تستحق دفعة تسويق، وشوف مقارنة المبيعات في لوحة المؤشرات." if ar
                    else "Pick two or three other products worth a push and compare them on the dashboard."),
            severity=(kpis.revenue_total or 0) * 0.1,
            kind="risk",
        ))

    # 5. Forecast direction
    if forecast is not None and forecast.ok and 30 in forecast.horizons:
        horizon = forecast.horizons[30]
        base = totals["revenue"] or 0.0
        if base > 0 and horizon.total < base * 0.95:
            gap = base - horizon.total
            alerts.append(Alert(
                title="التوقع أقل من الشهر اللي فات" if ar else "The forecast is below last month",
                detail=(f"توقع الـ30 يوم الجاية {human_money(horizon.total, lang)} مقابل {human_money(base, lang)} "
                        f"في آخر 30 يوم — فرق {human_money(gap, lang)}."
                        if ar else
                        f"The next 30 days project {human_money(horizon.total, lang)} against {human_money(base, lang)} "
                        f"in the last 30 days, a gap of {human_money(gap, lang)}."),
                action=("جهّز خطة للفرق ده: عرض أو حملة على المنتجات اللي هامشها عالي." if ar
                        else "Plan for the gap: a promotion or a campaign on your highest-margin products."),
                severity=gap,
                kind="forecast",
            ))

    # 6. Slow movers
    product_col = roles.get("product")
    if product_col and product_col in frame.columns and "quantity" in roles and roles["quantity"] in frame.columns:
        qty = pd.to_numeric(frame[roles["quantity"]], errors="coerce")
        value = pd.to_numeric(frame[roles["revenue"]], errors="coerce") if roles.get("revenue") in frame.columns else qty * 0
        table = pd.DataFrame({"p": frame[product_col].astype(str), "q": qty, "v": value}).dropna(subset=["q"])
        grouped = table.groupby("p").agg(units=("q", "sum"), revenue=("v", "sum")).sort_values("units")
        if len(grouped) >= 8:
            cut = max(int(len(grouped) * 0.25), 1)
            slow = grouped.head(cut)
            slow_share = float(slow["revenue"].sum()) / max(float(grouped["revenue"].sum()), 1) * 100
            if slow_share < 5:
                alerts.append(Alert(
                    title="أصناف بتاخد مجهود ومبتجيبش" if ar else "Slow movers taking space",
                    detail=(f"{human_number(cut, lang)} منتج (أبطأ ربع في المبيعات) بيعملوا "
                            f"{human_pct(slow_share)} من الإيراد بس."
                            if ar else
                            f"{human_number(cut, lang)} products (the slowest quarter) bring only {human_pct(slow_share)} of revenue."),
                    action=("جرّب سيناريو «أقطع البطيء» في تبويب السيناريوهات وشوف الفرق قبل ما تقرر." if ar
                            else "Try the cut-slow-stock scenario in the scenarios tab before deciding."),
                    severity=float(grouped["revenue"].sum()) * slow_share / 100,
                    kind="opportunity",
                ))

    # 7. Data quality
    score = (quality or {}).get("score")
    if score is not None and score < 75:
        alerts.append(Alert(
            title="جودة البيانات واطية" if ar else "Data quality is low",
            detail=(f"درجة الجودة {score} من 100. الأرقام اللي فوق مبنية على بيانات فيها مشاكل، "
                    f"فخد القرارات بعد التنظيف."
                    if ar else
                    f"Quality scores {score} of 100. The numbers above rest on data with problems, "
                    f"so decide after cleaning."),
            action=("افتح تبويب جودة البيانات وشوف أهم 3 مشاكل واصلّحها في الملف الأصلي." if ar
                    else "Open the data quality tab, fix the top three issues in the source file."),
            severity=50_000.0 if score < 50 else 20_000.0,
            kind="quality",
        ))

    alerts.sort(key=lambda item: item.severity, reverse=True)
    seen: set[str] = set()
    unique: list[Alert] = []
    for alert in alerts:
        if alert.title in seen:
            continue
        seen.add(alert.title)
        unique.append(alert)
    return unique[:7]
