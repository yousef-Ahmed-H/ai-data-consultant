"""Builds the demo file: one year of an Egyptian retail shop, with real mess.

Run it once to regenerate data/demo_sales.xlsx and data/demo_sales.csv:

    python make_demo.py

The mess is deliberate and listed in README.md, so the demo shows the cleaning
engine doing its job instead of a perfect file nobody has.
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

SEED = 20261207
HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "data"

PRODUCTS = [
    # name, category, unit price, cost
    ("ساعة ذكية", "ساعات", 650, 380),
    ("ساعة كلاسيك", "ساعات", 399, 240),
    ("ساعة عربي", "ساعات", 438, 260),
    ("ساعة IK", "ساعات", 438, 275),
    ("ساعة SKMEI", "ساعات", 680, 430),
    ("طقم هدايا فضة", "هدايا", 600, 360),
    ("طقم هدايا دهبي", "هدايا", 800, 520),
    ("إسوارة جلد", "إكسسوارات", 180, 90),
    ("محفظة جلد", "إكسسوارات", 250, 140),
    ("نظارة شمس", "إكسسوارات", 320, 170),
    ("عطر رجالي", "عطور", 450, 240),
]

PRODUCT_WEIGHTS = [24, 15, 12, 8, 7, 9, 5, 10, 6, 6, 5]

# Three ways the same product gets typed into the same sheet.
VARIANTS = {
    "ساعة ذكية": ["ساعة ذكية", "ساعة  ذكية", "ساعة ذكية "],
    "طقم هدايا دهبي": ["طقم هدايا دهبي", "طقم هدايا ذهبي"],
    "إسوارة جلد": ["إسوارة جلد", "اسوارة جلد"],
}

GOVERNORATES = ["القاهرة", "الجيزة", "الإسكندرية", "بني سويف", "المنيا", "أسيوط", "طنطا", "المنصورة", "الزقازيق", "أسوان"]
GOV_WEIGHTS = [30, 18, 14, 9, 7, 6, 6, 5, 3, 2]

FIRST_NAMES = ["أحمد", "محمود", "مصطفى", "كريم", "يوسف", "عمر", "حسن", "إبراهيم", "طارق", "شريف",
               "منى", "سارة", "نورهان", "هبة", "دعاء", "أمل", "رانيا", "مي", "إيمان", "فاطمة"]
LAST_NAMES = ["علي", "حسين", "السيد", "عبد الله", "مصطفى", "فؤاد", "الشريف", "سالم", "منصور", "حمدي",
              "النجار", "الصياد", "الحديدي", "خليل", "رمضان"]

NOTES = [""] * 24 + ["طلب من فيسبوك", "عميل قديم", "هدية", "الشحن على العميل", "استبدال مقاس"]


def _customers(count: int = 300) -> list[str]:
    seen: set[str] = set()
    names: list[str] = []
    while len(names) < count:
        name = f"{random.choice(FIRST_NAMES)} {random.choice(LAST_NAMES)}"
        if name in seen:
            continue
        seen.add(name)
        names.append(name)
    return names


def build() -> pd.DataFrame:
    random.seed(SEED)

    customers = _customers(300)
    # About 70 people buy again and again; the rest order once or twice. That is
    # what a real shop looks like, and it makes the repeat-rate KPI meaningful.
    loyal = customers[:70]
    casual = customers[70:]
    pool = loyal * 9 + casual

    rows = []
    start = date(2025, 12, 1)
    end = date(2026, 11, 30)
    total_days = (end - start).days + 1

    order_number = 1000
    for day_offset in range(total_days):
        day = start + timedelta(days=day_offset)
        # Growth over the year, a strong December, a weak summer, a spike in August.
        base = 2.6 + 1.9 * (day_offset / total_days)
        if day.month == 12:
            base *= 1.5
        if day.month in (6, 7):
            base *= 0.68
        if day.month == 8:
            base *= 1.4
        if day.weekday() == 4:  # Friday
            base *= 1.3
        order_count = max(0, int(random.gauss(base, base * 0.33)))

        for _ in range(order_count):
            order_number += 1
            customer = random.choice(pool)
            governorate = random.choices(GOVERNORATES, weights=GOV_WEIGHTS, k=1)[0]
            lines = random.choices([1, 1, 1, 2, 2, 3], k=1)[0]
            chosen = random.choices(PRODUCTS, weights=PRODUCT_WEIGHTS, k=lines)

            for product, category, price, cost in chosen:
                quantity = random.choices([1, 1, 1, 2, 2, 3], k=1)[0]
                discount = random.choice([0, 0, 0, 0, 0, 20, 30, 50, 75])
                if random.random() < 0.012:
                    quantity = -1  # a return
                    discount = 0
                if random.random() < 0.006:
                    quantity = 0  # a row someone saved by mistake
                total = quantity * price - discount

                # --- deliberate mess ---
                pick = random.random()
                if pick < 0.55:
                    date_cell = day.strftime("%Y-%m-%d")
                elif pick < 0.92:
                    date_cell = day.strftime("%d/%m/%Y")
                else:
                    date_cell = (day - date(1899, 12, 30)).days  # Excel serial number

                if random.random() < 0.06:
                    price_cell = str(price)
                elif random.random() < 0.04:
                    price_cell = "".join("٠١٢٣٤٥٦٧٨٩"[int(d)] for d in str(price)) + " ج.م"
                else:
                    price_cell = price

                if random.random() < 0.015:
                    total = total + random.choice([50, 100, -50, 200])

                rows.append({
                    "التاريخ": date_cell,
                    "رقم الطلب": f"ORD-{order_number}",
                    "اسم العميل": customer if random.random() > 0.07 else None,
                    "المحافظة": governorate if random.random() > 0.04 else None,
                    "المنتج": random.choice(VARIANTS.get(product, [product])),
                    "الفئة": category,
                    "الكمية": quantity,
                    "سعر الوحدة": price_cell,
                    "الخصم": discount,
                    "الإجمالي": total,
                    "التكلفة": cost * max(quantity, 0),
                    "ملاحظات": random.choice(NOTES) if random.random() > 0.82 else None,
                    "Unnamed: 12": None,
                })

    frame = pd.DataFrame(rows)

    # One absurd order: a typo of 25,000 instead of 650. Real files have these.
    outlier_index = frame.index[7]
    frame.loc[outlier_index, ["الكمية", "سعر الوحدة", "الإجمالي", "الخصم"]] = [1, 25000, 25000, 0]

    # Duplicate rows, exactly as a copy-paste leaves them.
    duplicates = frame.sample(n=28, random_state=SEED)
    frame = pd.concat([frame, duplicates], ignore_index=True)

    # A block of empty rows at the end, the classic Excel tail.
    empty = pd.DataFrame([{column: None for column in frame.columns}] * 5)
    frame = pd.concat([frame, empty], ignore_index=True)

    return frame.sample(frac=1.0, random_state=SEED).reset_index(drop=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    frame = build()
    csv_path = OUT / "demo_sales.csv"
    xlsx_path = OUT / "demo_sales.xlsx"
    frame.to_csv(csv_path, index=False, encoding="utf-8-sig")

    catalog = pd.DataFrame(
        [{"المنتج": name, "الفئة": category, "سعر البيع": price, "التكلفة": cost}
         for name, category, price, cost in PRODUCTS]
    )
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        frame.to_excel(writer, sheet_name="المبيعات", index=False)
        catalog.to_excel(writer, sheet_name="المنتجات", index=False)

    print(f"rows={len(frame)} cols={frame.shape[1]} orders={frame['رقم الطلب'].nunique()}")
    print(csv_path)
    print(xlsx_path)


if __name__ == "__main__":
    main()
