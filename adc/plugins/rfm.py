"""RFM: who is worth keeping, and who is about to be lost.

A shop pays for this because it turns an order file into a short list of names
to call. Everything here is computed from the cleaned frame: last order date,
number of orders, total revenue per customer.
"""

import pandas as pd

from ..textutil import human_money, human_number, human_pct
from .base import PluginResult

MANIFEST = {
    "id": "rfm-segments",
    "name_ar": "تقسيم العملاء (RFM)",
    "name_en": "Customer segments (RFM)",
    "version": "1.0.0",
    "needs": ["customer", "date", "revenue"],
    "outputs": ["kpi", "table"],
    "why": "مين يتحافظ عليه ومين هيسيبك، بأسماء وأرقام مش إحساس.",
}

# days since last order, and how many orders they made
CHAMPION_DAYS, CHAMPION_ORDERS = 30, 3
LOYAL_DAYS, LOYAL_ORDERS = 60, 2
NEW_DAYS = 30
RISK_DAYS = 120


def _segment(recency: float, orders: int) -> str:
    if recency <= CHAMPION_DAYS and orders >= CHAMPION_ORDERS:
        return "champion"
    if recency <= LOYAL_DAYS and orders >= LOYAL_ORDERS:
        return "loyal"
    if orders == 1 and recency <= NEW_DAYS:
        return "new"
    if recency <= RISK_DAYS:
        return "at_risk"
    return "lapsed"


LABELS = {
    "champion": ("أبطال", "Champions"),
    "loyal": ("مخلصين", "Loyal"),
    "new": ("جدد", "New"),
    "at_risk": ("في خطر", "At risk"),
    "lapsed": ("راحوا", "Lapsed"),
}


def run(frame: pd.DataFrame, roles: dict, lang: str = "ar") -> PluginResult:
    ar = lang == "ar"
    customer_col, date_col = roles["customer"], roles["date"]
    frame = frame[[customer_col, date_col] + ([roles["revenue"]] if roles.get("revenue") else [])].copy()
    frame["_date"] = pd.to_datetime(frame[date_col], errors="coerce")
    frame = frame.dropna(subset=["_date", customer_col])
    if frame.empty:
        return PluginResult("rfm-segments", "", skipped="مفيش صفوف فيها تاريخ وعميل." if ar else "no dated rows")

    if roles.get("revenue"):
        frame["_revenue"] = pd.to_numeric(frame[roles["revenue"]], errors="coerce").fillna(0.0)
    else:
        frame["_revenue"] = 0.0

    as_of = frame["_date"].max()
    grouped = frame.groupby(customer_col).agg(
        last_order=("_date", "max"), orders=("_date", "count"), revenue=("_revenue", "sum")
    )
    grouped["recency"] = (as_of - grouped["last_order"]).dt.days
    grouped["segment"] = [
        _segment(row.recency, int(row.orders)) for row in grouped.itertuples()
    ]

    total_revenue = float(grouped["revenue"].sum())
    total_customers = int(len(grouped))
    repeat_share = float((grouped["orders"] >= 2).mean() * 100)
    risk = grouped[grouped["segment"].isin(["at_risk", "lapsed"])]
    risk_revenue = float(risk["revenue"].sum())
    risk_share = (risk_revenue / total_revenue * 100) if total_revenue else 0.0

    rows = [
        {
            "key": "customers",
            "delta": None,
            "label": "العملاء" if ar else "Customers",
            "value": human_number(total_customers, lang),
            "hint": "عدد العملاء المختلفين في الملف" if ar else "Distinct customers in the file",
        },
        {
            "key": "repeat",
            "delta": None,
            "label": "نسبة المتكررين" if ar else "Repeat share",
            "value": human_pct(repeat_share),
            "hint": "اللي اشتروا أكتر من مرة" if ar else "More than one order",
        },
        {
            "key": "risk",
            "delta": None,
            "label": "إيراد في خطر" if ar else "Revenue at risk",
            "value": human_money(risk_revenue, lang),
            "hint": (f"{human_pct(risk_share)} من الإيراد، آخر طلب من أكتر من شهرين" if ar
                     else f"{human_pct(risk_share)} of revenue, last order over 2 months ago"),
        },
        {
            "key": "champions",
            "delta": None,
            "label": "أبطال" if ar else "Champions",
            "value": human_number(int((grouped["segment"] == "champion").sum()), lang),
            "hint": ("آخر طلب في 30 يوم و3 طلبات أو أكتر" if ar else "Ordered in 30 days, 3+ orders"),
        },
    ]

    table = grouped.groupby("segment").agg(customers=("orders", "size"), revenue=("revenue", "sum")).reset_index()
    table["share"] = (table["revenue"] / total_revenue * 100) if total_revenue else 0.0
    order = ["champion", "loyal", "new", "at_risk", "lapsed"]
    table["_order"] = table["segment"].map({name: i for i, name in enumerate(order)})
    table = table.sort_values("_order")

    out = pd.DataFrame({
        ("الشريحة" if ar else "Segment"): [LABELS[s][0 if ar else 1] for s in table["segment"]],
        ("عدد العملاء" if ar else "Customers"): table["customers"].astype(int).to_numpy(),
        ("الإيراد" if ar else "Revenue"): [human_money(v, lang) for v in table["revenue"]],
        ("نسبة الإيراد" if ar else "Revenue share"): [human_pct(v) for v in table["share"]],
    })

    note = ("الشريحة بتتحدد من آخر طلب وعدد الطلبات: أبطال = آخر طلب خلال 30 يوم و3 طلبات أو أكتر، "
            "مخلصين = خلال 60 يوم وطلبين، جدد = طلب واحد خلال 30 يوم، في خطر = آخر طلب خلال 4 شهور، "
            "وراحوا = أقدم من كده. الأرقام محسوبة على آخر تاريخ في الملف، مش على النهارده."
            if ar else
            "Segments come from days since the last order and order count: champions = within 30 days "
            "and 3+ orders, loyal = within 60 days and 2+, new = one order within 30 days, at risk = "
            "within 4 months, lapsed = older. Recency is measured from the last date in the file, not today.")
    return PluginResult("rfm-segments", "", note=note, rows=rows, table=out)
