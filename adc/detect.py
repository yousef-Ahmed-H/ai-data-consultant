"""Guessing what the file is about from its column names and types.

Two jobs: find the role of each column (date, revenue, product, customer ...)
and guess the business type (retail, e-commerce, HR, finance ...) so the KPIs
and the wording of the summary fit the data instead of being generic.
"""

from __future__ import annotations

import pandas as pd

from . import textutil

# Longest keyword wins, so "سعر الوحدة" beats "سعر" and "إجمالي" beats "سعر".
ROLE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "revenue": (
        "الاجمالي", "اجمالي", "إجمالي", "المبلغ", "قيمه", "قيمة", "صافي", "ايراد", "إيراد",
        "مبيعات", "total", "revenue", "amount", "sales", "net", "gross", "turnover",
    ),
    "price": ("سعر الوحده", "سعر الوحدة", "سعر", "ثمن", "price", "unit price", "rate"),
    "cost": ("تكلفه", "تكلفة", "سعر الشراء", "شراء", "cost", "cogs", "purchase"),
    "profit": ("ربح", "الربح", "هامش", "profit", "margin"),
    "discount": ("خصم", "discount", "rebate"),
    "quantity": ("كميه", "كمية", "عدد", "قطع", "qty", "quantity", "units", "count"),
    "order": (
        "رقم الطلب", "كود الطلب", "رقم الفاتوره", "رقم الفاتورة", "فاتوره", "فاتورة",
        "order id", "order no", "invoice", "order", "transaction", "id",
    ),
    "customer": ("اسم العميل", "العميل", "عميل", "customer", "client", "buyer", "account name"),
    "product": ("اسم المنتج", "المنتج", "منتج", "صنف", "product", "item", "sku", "goods"),
    "category": ("فئه", "فئة", "تصنيف", "نوع", "category", "type", "segment"),
    "region": (
        "محافظه", "محافظة", "مدينه", "مدينة", "منطقه", "منطقة", "فرع", "دوله", "دولة",
        "region", "city", "governorate", "branch", "country", "area",
    ),
    "channel": ("قناه", "قناة", "مصدر", "channel", "source", "platform", "campaign", "حمله", "حملة"),
    "employee": ("موظف", "الموظف", "مندوب", "employee", "staff", "agent", "rep"),
    "department": ("اداره", "إدارة", "قسم", "department", "team", "فريق"),
    "salary": ("راتب", "الراتب", "اجر", "أجر", "salary", "wage", "payroll"),
    "expense": ("مصروف", "مصاريف", "expense", "spend", "spent"),
    "stock": ("مخزون", "رصيد", "متاح", "stock", "inventory", "on hand", "available"),
    "status": ("حاله", "حالة", "status", "state"),
}

# Roles that only make sense on the right dtype.
NUMERIC_ROLES = {"revenue", "price", "cost", "profit", "discount", "quantity", "salary", "expense", "stock"}

ROLE_LABELS = {
    "date": ("التاريخ", "Date"),
    "revenue": ("الإيراد", "Revenue"),
    "price": ("سعر الوحدة", "Unit price"),
    "cost": ("التكلفة", "Cost"),
    "profit": ("الربح", "Profit"),
    "discount": ("الخصم", "Discount"),
    "quantity": ("الكمية", "Quantity"),
    "order": ("رقم الطلب", "Order ID"),
    "customer": ("العميل", "Customer"),
    "product": ("المنتج", "Product"),
    "category": ("الفئة", "Category"),
    "region": ("المحافظة", "Region"),
    "channel": ("القناة", "Channel"),
    "employee": ("الموظف", "Employee"),
    "department": ("الإدارة", "Department"),
    "salary": ("الراتب", "Salary"),
    "expense": ("المصروف", "Expense"),
    "stock": ("المخزون", "Stock"),
    "status": ("الحالة", "Status"),
}


def role_label(role: str, lang: str = "ar") -> str:
    pair = ROLE_LABELS.get(role)
    if not pair:
        return role
    return pair[0] if lang == "ar" else pair[1]


def map_roles(frame: pd.DataFrame) -> dict[str, str]:
    """Assign at most one column per role, best keyword match first."""
    candidates: list[tuple[float, str, str]] = []  # (score, role, column)
    for column in frame.columns:
        name = textutil.match_key(column)
        is_numeric = pd.api.types.is_numeric_dtype(frame[column])
        is_date = pd.api.types.is_datetime64_any_dtype(frame[column])
        for role, keywords in ROLE_KEYWORDS.items():
            if role in NUMERIC_ROLES and not is_numeric:
                continue
            for keyword in keywords:
                key = textutil.match_key(keyword)
                if key and key in name:
                    score = len(key) + (2 if name.startswith(key) else 0)
                    if role in NUMERIC_ROLES:
                        score += 1
                    candidates.append((score, role, column))
                    break

    candidates.sort(key=lambda item: item[0], reverse=True)
    roles: dict[str, str] = {}
    used_columns: set[str] = set()
    for score, role, column in candidates:
        if role in roles or column in used_columns:
            continue
        roles[role] = column
        used_columns.add(column)

    # The date role comes from dtype, not from the name alone.
    date_columns = [c for c in frame.columns if pd.api.types.is_datetime64_any_dtype(frame[c])]
    if date_columns:
        preferred = [c for c in date_columns if textutil.looks_like_date_column(c)]
        roles["date"] = (preferred or date_columns)[0]

    # Revenue can be derived from quantity x price when the file has no total.
    if "revenue" not in roles and "price" in roles and "quantity" in roles:
        roles["_derived_revenue"] = True
    return roles


BUSINESS_TYPES = {
    "retail": (
        "متاجر التجزئة",
        "Retail",
        "بيانات مبيعات منتجات بكميات وأسعار: مناسب لمتجر أو براند.",
        "Product sales with quantities and prices: fits a shop or a brand.",
    ),
    "ecommerce": (
        "التجارة الإلكترونية",
        "E-commerce",
        "طلبات أونلاين فيها رقم طلب وقناة أو محافظة: مناسب لمتجر إلكتروني.",
        "Online orders with order IDs and a channel or region: fits an online store.",
    ),
    "sales": (
        "المبيعات",
        "Sales",
        "إيراد وعملاء بدون تفاصيل منتجات: مناسب لفريق مبيعات أو خدمات.",
        "Revenue and customers without product detail: fits a sales team or services.",
    ),
    "inventory": (
        "المخزون",
        "Inventory",
        "أصناف وكميات ومخزون: مناسب لإدارة مستودع أو مخزن.",
        "Items, quantities and stock levels: fits warehouse management.",
    ),
    "hr": (
        "الموارد البشرية",
        "HR",
        "موظفين ورواتب وإدارات: مناسب لملف HR.",
        "Employees, salaries and departments: fits an HR file.",
    ),
    "finance": (
        "المالية",
        "Finance",
        "مصروفات أو أرباح وحسابات: مناسب لتقارير مالية.",
        "Expenses or profit with accounts: fits financial reporting.",
    ),
    "marketing": (
        "التسويق",
        "Marketing",
        "حملات ومصروف إعلاني: مناسب لتقارير أداء التسويق.",
        "Campaigns and ad spend: fits marketing performance reporting.",
    ),
    "generic": (
        "بيانات عامة",
        "General data",
        "مفيش شكل تجاري واضح، فهنحلل الأرقام والتوزيعات المتاحة.",
        "No clear business shape, so the analysis covers numbers and distributions.",
    ),
}


def guess_business_type(roles: dict, columns: list[str]) -> tuple[str, float, list[str]]:
    """Return (type_key, confidence 0-1, reasons)."""
    names = " ".join(textutil.match_key(c) for c in columns)
    has = lambda role: role in roles  # noqa: E731
    scores: dict[str, float] = {key: 0.0 for key in BUSINESS_TYPES}
    reasons: dict[str, list[str]] = {key: [] for key in BUSINESS_TYPES}

    if has("product") and (has("quantity") or has("price")):
        scores["retail"] += 3
        reasons["retail"].append("product+qty")
    if has("revenue"):
        for key in ("retail", "ecommerce", "sales", "finance"):
            scores[key] += 1
    if has("order"):
        scores["ecommerce"] += 2
        scores["sales"] += 1
    if has("channel") or has("region"):
        scores["ecommerce"] += 1
        reasons["ecommerce"].append("channel/region")
    if has("customer") and not has("product"):
        scores["sales"] += 2
        reasons["sales"].append("customer, no product")
    if has("product") and has("stock"):
        scores["inventory"] += 3
        reasons["inventory"].append("product+stock")
    if has("employee") or has("salary"):
        scores["hr"] += 3
        reasons["hr"].append("employee/salary")
    if has("department"):
        scores["hr"] += 1
    if has("expense") or has("profit"):
        scores["finance"] += 2
        reasons["finance"].append("expense/profit")
    if has("channel") and ("حمله" in names or "campaign" in names or "مصروف" in names):
        scores["marketing"] += 2
        reasons["marketing"].append("campaign spend")

    best = max(scores, key=lambda key: scores[key])
    if scores[best] <= 0:
        return "generic", 0.3, ["no clear shape"]
    total = sum(scores.values()) or 1
    confidence = min(0.95, 0.45 + 0.55 * (scores[best] / total))
    return best, confidence, reasons[best]


def describe_business(key: str, lang: str = "ar") -> tuple[str, str]:
    label_ar, label_en, desc_ar, desc_en = BUSINESS_TYPES.get(key, BUSINESS_TYPES["generic"])
    return (label_ar, desc_ar) if lang == "ar" else (label_en, desc_en)
