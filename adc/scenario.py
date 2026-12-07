"""Scenario simulator: "what if" answered from the user's own numbers.

Every scenario shows the assumption it needs in one line and lets the user move
it. Nothing here presents an invented multiplier as a fact: where the data does
not contain the answer (a marketing response, a price elasticity), the number is
an input with a default, labelled as an assumption.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .textutil import human_money, human_number, human_pct


@dataclass
class Scenario:
    key: str
    title: str
    assumption: str
    before: dict
    after: dict
    note: str = ""
    rows: list = field(default_factory=list)


def _totals(frame: pd.DataFrame, roles: dict) -> dict:
    out = {"revenue": 0.0, "cost": 0.0, "profit": 0.0, "orders": 0, "units": 0.0, "margin": None}
    if "revenue" in roles and roles["revenue"] in frame.columns:
        out["revenue"] = float(pd.to_numeric(frame[roles["revenue"]], errors="coerce").sum())
    elif roles.get("_derived_revenue"):
        out["revenue"] = float(
            (pd.to_numeric(frame[roles["quantity"]], errors="coerce")
             * pd.to_numeric(frame[roles["price"]], errors="coerce")).sum()
        )
    if "cost" in roles and roles["cost"] in frame.columns:
        out["cost"] = float(pd.to_numeric(frame[roles["cost"]], errors="coerce").sum())
    out["profit"] = out["revenue"] - out["cost"]
    if out["revenue"] > 0:
        out["margin"] = out["profit"] / out["revenue"] * 100
    if "order" in roles and roles["order"] in frame.columns:
        out["orders"] = int(frame[roles["order"]].nunique())
    if "quantity" in roles and roles["quantity"] in frame.columns:
        out["units"] = float(pd.to_numeric(frame[roles["quantity"]], errors="coerce").sum())
    return out


def window(frame: pd.DataFrame, roles: dict, days: int = 30) -> tuple[pd.DataFrame, str]:
    date_col = roles.get("date")
    if not date_col or date_col not in frame.columns:
        return frame, ""
    dates = pd.to_datetime(frame[date_col], errors="coerce")
    end = dates.max()
    if pd.isna(end):
        return frame, ""
    sliced = frame[dates > end - pd.Timedelta(days=days)]
    if sliced.empty:
        return frame, ""
    label = f"آخر {days} يوم"
    return sliced, label


def marketing(base: pd.DataFrame, roles: dict, delta_pct: float, elasticity: float, monthly_spend: float, lang: str = "ar") -> Scenario:
    ar = lang == "ar"
    before = _totals(base, roles)
    change = delta_pct / 100.0
    order_lift = change * elasticity
    after = dict(before)
    after["orders"] = int(round(before["orders"] * (1 + order_lift)))
    after["revenue"] = before["revenue"] * (1 + order_lift)
    after["cost"] = before["cost"] * (1 + order_lift)
    after["profit"] = after["revenue"] - after["cost"] - monthly_spend
    after["margin"] = (after["profit"] / after["revenue"] * 100) if after["revenue"] else None
    assumption = (
        f"افتراض: كل 1% زيادة في الإنفاق التسويقي بتجيب {human_number(elasticity, lang, 1)}% زيادة في الأوردرات "
        f"(مرونة = {human_number(elasticity, lang, 1)}). ده افتراض بتعدّله إنت، مش رقم من بياناتك. "
        f"متوسط قيمة الطلب بيفضل زي ما هو، وتكلفة الإنفاق الإضافي {human_money(monthly_spend, lang)}."
        if ar else
        f"Assumption: each 1% more marketing spend brings {human_number(elasticity, lang, 1)}% more orders "
        f"(elasticity = {human_number(elasticity, lang, 1)}). That is an input you set, not a number from your data. "
        f"Average order value stays flat and the extra spend is {human_money(monthly_spend, lang)}."
    )
    note = (
        "لو مفيش عمود للمصروف التسويقي في ملفك، الزيادة في الإنفاق لازم تدخلها إنت في الخانة فوق."
        if ar else
        "If your file has no marketing spend column, enter the extra spend yourself in the field above."
    )
    return Scenario(
        key="marketing",
        title=(f"تسويق +{human_number(delta_pct, lang, 0)}%" if ar else f"Marketing +{human_number(delta_pct, lang, 0)}%"),
        assumption=assumption, before=before, after=after, note=note,
    )


def pricing(base: pd.DataFrame, roles: dict, delta_pct: float, elasticity: float, lang: str = "ar") -> Scenario:
    ar = lang == "ar"
    before = _totals(base, roles)
    change = delta_pct / 100.0
    volume_change = change * elasticity
    after = dict(before)
    after["units"] = before["units"] * (1 + volume_change)
    after["revenue"] = before["revenue"] * (1 + change) * (1 + volume_change)
    after["cost"] = before["cost"] * (1 + volume_change)
    after["profit"] = after["revenue"] - after["cost"]
    after["margin"] = (after["profit"] / after["revenue"] * 100) if after["revenue"] else None
    assumption = (
        f"افتراض: مرونة السعر {human_number(elasticity, lang, 1)} — يعني كل 1% زيادة في السعر بتنقّص الكمية "
        f"{human_number(abs(elasticity), lang, 1)}%. ده افتراض بتعدّله، والبيانات مالهاش علاقة بيه. "
        f"التكلفة للوحدة ثابتة."
        if ar else
        f"Assumption: price elasticity {human_number(elasticity, lang, 1)}: each 1% higher price cuts volume by "
        f"{human_number(abs(elasticity), lang, 1)}%. That is an input you set, not something your data measures. "
        f"Unit cost stays flat."
    )
    note = (
        "لو السوق مش حسّاس للسعر، خلي المرونة قريبة من صفر؛ ولو الأصناف أساسية، خليها -0.5."
        if ar else
        "If your market is insensitive to price keep elasticity near zero; for staples use -0.5."
    )
    return Scenario(
        key="pricing",
        title=(f"أسعار +{human_number(delta_pct, lang, 0)}%" if ar else f"Prices +{human_number(delta_pct, lang, 0)}%"),
        assumption=assumption, before=before, after=after, note=note,
    )


def slow_stock(frame: pd.DataFrame, roles: dict, base: pd.DataFrame, cutoff_pct: float, lang: str = "ar") -> Scenario:
    ar = lang == "ar"
    before = _totals(base, roles)
    product_col = roles.get("product")
    quantity_col = roles.get("quantity")
    revenue_col = roles.get("revenue")
    cost_col = roles.get("cost")
    if not product_col or product_col not in frame.columns or not quantity_col or quantity_col not in frame.columns:
        return Scenario(
            key="slow", title=("أقطع البطيء" if ar else "Cut slow stock"),
            assumption=("محتاج عمود المنتج وعمود الكمية عشان أحدد البطيء." if ar
                        else "A product column and a quantity column are needed to find slow movers."),
            before=before, after=before,
        )
    source = base if len(base) else frame
    qty = pd.to_numeric(source[quantity_col], errors="coerce")
    revenue = pd.to_numeric(source[revenue_col], errors="coerce") if revenue_col in source.columns else qty * 0
    cost = pd.to_numeric(source[cost_col], errors="coerce") if cost_col in source.columns else revenue * 0
    table = pd.DataFrame({"p": source[product_col].astype(str), "q": qty, "r": revenue, "c": cost}).dropna(subset=["q"])
    grouped = table.groupby("p").agg(units=("q", "sum"), revenue=("r", "sum"), cost=("c", "sum")).sort_values("units")
    if grouped.empty:
        return Scenario(key="slow", title=("أقطع البطيء" if ar else "Cut slow stock"),
                        assumption=("مفيش بيانات كفاية." if ar else "Not enough data."),
                        before=before, after=before)
    cut = max(int(round(len(grouped) * cutoff_pct / 100.0)), 1)
    slow = grouped.head(cut)
    lost_revenue = float(slow["revenue"].sum())
    lost_cost = float(slow["cost"].sum())
    lost_profit = lost_revenue - lost_cost
    after = dict(before)
    after["revenue"] = before["revenue"] - lost_revenue
    after["cost"] = before["cost"] - lost_cost
    after["profit"] = after["revenue"] - after["cost"]
    after["margin"] = (after["profit"] / after["revenue"] * 100) if after["revenue"] else None
    share = lost_revenue / before["revenue"] * 100 if before["revenue"] else 0.0
    assumption = (
        f"بنشيل أبطأ {human_number(cutoff_pct, lang, 0)}% من الأصناف في عدد الوحدات المبيعة "
        f"({human_number(cut, lang)} منتج). بنفترض إن إيرادهم بيتشال معاهم، وإن رأس المال المحبوس فيهم "
        f"بقيمة تكلفتهم {human_money(lost_cost, lang)} بيتحرر. مفيش بيانات مخزون في الملف، فده تقدير."
        if ar else
        f"We drop the slowest {human_number(cutoff_pct, lang, 0)}% of products by units sold ({human_number(cut, lang)} products). "
        f"Their revenue goes with them and the capital tied up in them, {human_money(lost_cost, lang)} at cost, is freed. "
        f"There is no inventory data in the file, so this is an estimate."
    )
    rows = [
        {"product": str(name), "units": float(row["units"]), "revenue": float(row["revenue"])}
        for name, row in slow.head(10).iterrows()
    ]
    return Scenario(
        key="slow",
        title=(f"أقطع أبطأ {human_number(cutoff_pct, lang, 0)}% من الأصناف" if ar
               else f"Cut the slowest {human_number(cutoff_pct, lang, 0)}%"),
        assumption=assumption, before=before, after=after,
        note=(f"الإيراد اللي هيتشال {human_money(lost_revenue, lang)} ({human_pct(share)} من إيراد الفترة)، "
              f"والربح اللي هيتشال {human_money(lost_profit, lang)}."
              if ar else
              f"Revenue removed {human_money(lost_revenue, lang)} ({human_pct(share)} of the period), "
              f"profit removed {human_money(lost_profit, lang)}."),
        rows=rows,
    )
