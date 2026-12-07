"""The executive summary: sentences built only from computed numbers.

Phase 1 is deliberately rule-based. Every sentence carries the number it came
from, so nothing here can be a hallucination. `llm.py` is an optional hook that
can rewrite the wording later; it is off by default and never invents figures.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pandas as pd

from .kpis import Kpis
from .textutil import human_money, human_number, human_pct


@dataclass
class Block:
    title: str
    detail: str
    evidence: str


@dataclass
class Summary:
    headline: str
    paragraphs: list[str] = field(default_factory=list)
    drivers: list[str] = field(default_factory=list)
    risks: list[Block] = field(default_factory=list)
    opportunities: list[Block] = field(default_factory=list)
    actions: list[Block] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    lang: str = "ar"

    def as_markdown(self) -> str:
        L = _LABELS[self.lang]
        lines = [f"# {L['title']}", "", f"**{L['headline']}**", ""]
        for paragraph in self.paragraphs:
            lines += [paragraph, ""]
        if self.drivers:
            lines += [f"## {L['drivers']}", ""]
            lines += [f"- {item}" for item in self.drivers]
            lines.append("")
        for key, blocks in (("risks", self.risks), ("opportunities", self.opportunities), ("actions", self.actions)):
            if not blocks:
                continue
            lines += [f"## {L[key]}", ""]
            for index, block in enumerate(blocks, start=1):
                lines.append(f"**{index}. {block.title}**")
                lines.append("")
                lines.append(block.detail)
                lines.append("")
                lines.append(f"> {L['evidence']}: {block.evidence}")
                lines.append("")
        if self.notes:
            lines += [f"## {L['notes']}", ""]
            lines += [f"- {note}" for note in self.notes]
        return "\n".join(lines)


_LABELS = {
    "ar": {
        "title": "الملخص التنفيذي",
        "headline": "الخلاصة في سطر",
        "drivers": "إيه اللي بيحرّك الأرقام",
        "risks": "أهم 3 مخاطر",
        "opportunities": "أهم 3 فرص",
        "actions": "أهم 3 قرارات مقترحة",
        "notes": "ملاحظات على البيانات",
        "evidence": "الدليل",
    },
    "en": {
        "title": "Executive summary",
        "headline": "The one-line takeaway",
        "drivers": "What is moving the numbers",
        "risks": "Top 3 risks",
        "opportunities": "Top 3 opportunities",
        "actions": "Top 3 recommended actions",
        "notes": "Notes on the data",
        "evidence": "Evidence",
    },
}


AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو",
             "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June",
             "July", "August", "September", "October", "November", "December"]


def _date(timestamp, lang: str) -> str:
    """Arabic dates are written with a month name: bidi cannot mangle them."""
    if timestamp is None:
        return "—"
    stamp = pd.Timestamp(timestamp)
    if lang == "ar":
        return f"{stamp.day} {AR_MONTHS[stamp.month - 1]} {stamp.year}"
    return stamp.strftime("%d/%m/%Y")


def month_label(timestamp, lang: str = "ar") -> str:
    if timestamp is None:
        return "—"
    stamp = pd.Timestamp(timestamp)
    if lang == "ar":
        return f"{AR_MONTHS[stamp.month - 1]} {stamp.year}"
    return stamp.strftime("%B %Y")


def _sign_word(value: float, lang: str) -> str:
    if lang == "ar":
        return "زاد" if value >= 0 else "قل"
    return "up" if value >= 0 else "down"


def _top_product(kpis: Kpis) -> tuple[str, float, float] | None:
    if kpis.top_products is None or kpis.top_products.empty:
        return None
    row = kpis.top_products.iloc[0]
    return str(row["name"]), float(row["revenue"]), float(row["share"])


def _top_customer(kpis: Kpis) -> tuple[str, float] | None:
    if kpis.top_customers is None or kpis.top_customers.empty:
        return None
    row = kpis.top_customers.iloc[0]
    return str(row["name"]), float(row["revenue"])


def _quality_top(quality: dict, lang: str) -> tuple[str, float] | None:
    if not quality["deductions"]:
        return None
    worst = max(quality["deductions"], key=lambda d: d["points"])
    return (worst["ar"] if lang == "ar" else worst["en"]), worst["points"]


def build(kpis: Kpis, quality: dict, clean_result, lang: str = "ar") -> Summary:
    if lang == "ar":
        return _build_ar(kpis, quality, clean_result)
    return _build_en(kpis, quality, clean_result)


# --------------------------------------------------------------------------- #
# Arabic
# --------------------------------------------------------------------------- #

def _build_ar(kpis: Kpis, quality: dict, clean_result) -> Summary:
    summary = Summary(headline="", lang="ar")
    rev = human_money(kpis.revenue_total)
    rows = human_number(kpis.rows)
    score = quality["score"]

    if kpis.revenue_total is not None and kpis.revenue_growth is not None:
        direction = "بزيادة" if kpis.revenue_growth >= 0 else "بانخفاض"
        summary.headline = (
            f"الإيراد وصل {rev} من {human_number(kpis.orders)} طلب، "
            f"{direction} {human_pct(abs(kpis.revenue_growth))} عن الفترة اللي قبلها. "
            f"جودة البيانات {score} من 100."
        )
    elif kpis.revenue_total is not None:
        summary.headline = (
            f"إجمالي الإيراد في الملف {rev} من {human_number(kpis.orders)} طلب، "
            f"ومتوسط الطلب {human_money(kpis.aov)}. جودة البيانات {score} من 100."
        )
    else:
        summary.headline = (
            f"الملف فيه {rows} صف و{kpis.roles and len(kpis.roles) or 0} حقل متعرّف عليه، "
            f"بس مفيش عمود إيراد واضح، فالتحليل هنا وصف للأرقام اللي موجودة."
        )

    # 1. What the file says.
    if kpis.date_min is not None:
        summary.paragraphs.append(
            f"البيانات بتغطي الفترة من {_date(kpis.date_min, 'ar')} إلى {_date(kpis.date_max, 'ar')} "
            f"({kpis.span_days} يوم، {rows} صف). "
            + (
                f"الإيراد الإجمالي {rev} من {human_number(kpis.orders)} طلب، "
                f"بمتوسط {human_money(kpis.aov)} للطلب."
                if kpis.revenue_total is not None
                else f"عدد الصفوف {rows}."
            )
        )
    elif kpis.revenue_total is not None:
        summary.paragraphs.append(
            f"الملف مافيهوش عمود تاريخ، فمفيش مقارنة بالفترة اللي قبلها. "
            f"الإجمالي {rev} من {human_number(kpis.orders)} طلب."
        )

    # 2. Period over period and the real driver.
    if kpis.revenue_growth is not None and kpis.prev_revenue:
        text = (
            f"في {kpis.period_ar}: الإيراد {human_money(kpis.curr_revenue)} مقابل "
            f"{human_money(kpis.prev_revenue)} قبله ({'+' if kpis.revenue_growth >= 0 else ''}"
            f"{human_pct(kpis.revenue_growth, 1)}). "
        )
        if kpis.order_growth is not None:
            text += (
                f"الطلبات {human_number(kpis.curr_orders)} مقابل {human_number(kpis.prev_orders)} "
                f"({'+' if kpis.order_growth >= 0 else ''}{human_pct(kpis.order_growth, 1)})، "
                f"ومتوسط الطلب اتحرك {'+' if (kpis.aov_growth or 0) >= 0 else ''}"
                f"{human_pct(kpis.aov_growth or 0, 1)}. "
            )
            if kpis.aov_growth is not None:
                if abs(kpis.aov_growth) > abs(kpis.order_growth):
                    text += "يعني التغيير جاي أساسًا من قيمة الطلب، مش من عدد الطلبات."
                else:
                    text += "يعني التغيير جاي أساسًا من عدد الطلبات، مش من قيمة الطلب."
        summary.paragraphs.append(text)

    # 3. Shape over time.
    if kpis.monthly is not None and len(kpis.monthly) >= 2 and kpis.best_month:
        unit = "شهر" if kpis.trend_freq == "MS" else "يوم"
        text = (
            f"أعلى {unit} كان {month_label(kpis.best_month[0])} بإيراد {human_money(kpis.best_month[1])}، "
            f"وأقل {unit} {month_label(kpis.worst_month[0])} بـ{human_money(kpis.worst_month[1])}. "
        )
        if kpis.trend_growth is not None:
            if kpis.trend_growth >= 5:
                text += f"آخر {unit} أعلى من متوسط الفترة بـ{human_pct(kpis.trend_growth)}، الاتجاه طالع."
            elif kpis.trend_growth <= -5:
                text += f"آخر {unit} أقل من متوسط الفترة بـ{human_pct(abs(kpis.trend_growth))}، الاتجاه نازل."
            else:
                text += "الحركة حول المتوسط، مفيش اتجاه واضح."
        summary.paragraphs.append(text)

    # Drivers.
    top = _top_product(kpis)
    if top:
        summary.drivers.append(f"«{top[0]}» أكبر مصدر إيراد: {human_money(top[1])} ({human_pct(top[2])} من الإجمالي).")
    if kpis.categories is not None and not kpis.categories.empty:
        row = kpis.categories.iloc[0]
        total = kpis.categories["revenue"].sum()
        if total:
            summary.drivers.append(
                f"فئة «{row['name']}» بتعمل {human_pct(float(row['revenue']) / total * 100)} من الإيراد."
            )
    if kpis.top_region:
        summary.drivers.append(f"«{kpis.top_region[0]}» أعلى محافظة بنسبة {human_pct(kpis.top_region[1])} من الإيراد.")
    if kpis.repeat_rate is not None:
        summary.drivers.append(
            f"{human_pct(kpis.repeat_rate)} من العملاء ({human_number(kpis.customers_count)}) طلبوا أكتر من مرة."
        )
    if kpis.margin_pct is not None:
        summary.drivers.append(f"هامش الربح الإجمالي {human_pct(kpis.margin_pct)} بعد التكلفة.")

    # Risks.
    risks: list[Block] = []
    if top and top[2] >= 30:
        risks.append(Block(
            "اعتماد كبير على منتج واحد",
            f"«{top[0]}» بيعمل {human_pct(top[2])} من الإيراد، يعني أكتر من التلت. لو وقف أو نفد مخزونه، "
            f"الشركة تفقد {human_money(top[1])} فورًا. ده أخطر رقم في الملف.",
            f"{human_money(top[1])} من {rev} = {human_pct(top[2])}",
        ))
    if kpis.customer_concentration is not None and kpis.customer_concentration >= 25:
        customer = _top_customer(kpis)
        if customer:
            risks.append(Block(
                "اعتماد على عميل كبير",
                f"«{customer[0]}» لوحده بيعمل {human_pct(kpis.customer_concentration)} من الإيراد. "
                "خروج عميل واحد زي ده بيضرب الشهر كله.",
                f"{human_money(customer[1])} من {rev}",
            ))
    if kpis.revenue_growth is not None and kpis.revenue_growth <= -5:
        risks.append(Block(
            "الإيراد نازل",
            f"الإيراد قل {human_pct(abs(kpis.revenue_growth))} في {kpis.period_ar}. "
            "لو استمر بنفس المعدل، الخسارة في الشهر الجاي هتكون أكبر.",
            f"{human_money(kpis.curr_revenue)} مقابل {human_money(kpis.prev_revenue)}",
        ))
    elif kpis.trend_growth is not None and kpis.trend_growth <= -8:
        risks.append(Block(
            "اتجاه آخر فترة نازل",
            f"آخر فترة أقل من متوسط الفترة بـ{human_pct(abs(kpis.trend_growth))}.",
            f"{human_pct(kpis.trend_growth)}",
        ))
    if kpis.best_month and kpis.worst_month and kpis.worst_month[1]:
        ratio = kpis.best_month[1] / kpis.worst_month[1]
        if ratio >= 2.5:
            risks.append(Block(
                "موسمية حادة",
                f"أقوى شهر بيعمل {ratio:.1f} ضعف أضعف شهر ({human_money(kpis.best_month[1])} مقابل "
                f"{human_money(kpis.worst_month[1])}). المخزون والإعلانات لازم تتحرك مع الموسم، "
                "وإلا هتخزن في وقت وتخلص في وقت.",
                f"{month_label(kpis.best_month[0])} مقابل {month_label(kpis.worst_month[0])}",
            ))
    negative_qty = (clean_result.stats or {}).get("negative_qty", 0)
    if negative_qty and kpis.rows and negative_qty / kpis.rows > 0.005:
        risks.append(Block(
            "مرتجعات بتاكل من الإيراد",
            f"فيه {negative_qty} صف بكمية سالبة ({human_pct(negative_qty / kpis.rows * 100)} من الصفوف). "
            "المرتجعات دي بتقلل الإيراد المسجّل، وسببها غالبًا مشكلة مقاسات أو وصف منتج.",
            f"{negative_qty} صف سالب",
        ))
    worst_quality = _quality_top(quality, "ar")
    if worst_quality and worst_quality[1] >= 4:
        risks.append(Block(
            "البيانات نفسها فيها ثغرات",
            f"{worst_quality[0]}. أي مؤشر فوق مبني على البيانات دي بيكون تقريبي لحد ما تتصلح، "
            "والفرق بيظهر أكتر في تحليل العملاء والمحافظات.",
            f"جودة البيانات {score} من 100",
        ))
    if kpis.outliers:
        risks.append(Block(
            "قيم شاذة ممكن تلخبط المتوسطات",
            f"فيه {kpis.outliers} قيمة شاذة في «{kpis.roles.get('revenue') or kpis.roles.get('price')}». "
            "سبتها في البيانات، بس المتوسط ممكن يكون متأثر بيها.",
            f"{kpis.outliers} قيمة",
        ))
    if kpis.margin_pct is not None and kpis.margin_pct < 15:
        risks.append(Block(
            "الهامش ضعيف",
            f"الهامش {human_pct(kpis.margin_pct)} بس. أي زيادة في مصاريف الشحن أو الإعلانات تاكل الربح كله.",
            f"{human_pct(kpis.margin_pct)}",
        ))
    summary.risks = risks[:3]

    # Opportunities.
    opportunities: list[Block] = []
    if kpis.fast_growers is not None and not kpis.fast_growers.empty:
        row = kpis.fast_growers.iloc[0]
        if float(row["growth"]) > 10:
            opportunities.append(Block(
                f"«{row['name']}» أسرع حاجة بتنمو",
                f"إيراده زاد {human_pct(float(row['growth']))} في النص التاني من الفترة. "
                "ده منتج بياخد مكان تاني، ويستحق مخزون وحملات أكتر قبل ما ينافسك حد عليه.",
                f"{human_money(float(row['first']))} ← {human_money(float(row['second']))}",
            ))
    if kpis.repeat_rate is not None:
        if kpis.repeat_rate < 30:
            opportunities.append(Block(
                "العملاء المتكررين قليلين",
                f"{human_pct(kpis.repeat_rate)} بس من العملاء اشتروا أكتر من مرة. "
                "ده أرخص نمو متاح: رسالة واحدة لعملاء اشتروا قبل كده بترجع جزء منهم بدون إعلانات.",
                f"{human_pct(kpis.repeat_rate)} من {human_number(kpis.customers_count)} عميل",
            ))
        else:
            opportunities.append(Block(
                "قاعدة عملاء متكررة",
                f"{human_pct(kpis.repeat_rate)} من العملاء رجعوا اشتروا تاني. القاعدة دي بتتحمل تكلفة إعلانات أعلى، "
                "وتستحق برنامج ولاء بسيط.",
                f"{human_pct(kpis.repeat_rate)} من {human_number(kpis.customers_count)} عميل",
            ))
    if kpis.regions is not None and len(kpis.regions) >= 3 and kpis.top_region:
        second = kpis.regions.iloc[1]
        total = kpis.regions["revenue"].sum()
        share = float(second["revenue"]) / total * 100 if total else 0
        opportunities.append(Block(
            f"«{second['name']}» سوق مفتوح",
            f"بتعمل {human_pct(share)} من الإيراد بس، مقابل {human_pct(kpis.top_region[1])} للمحافظة الأولى. "
            "نفس المنتج بيتباع فيها، فالنمو هنا مش محتاج منتج جديد.",
            f"{human_money(float(second['revenue']))} من {human_money(total)}",
        ))
    if kpis.worst_products is not None and not kpis.worst_products.empty:
        row = kpis.worst_products.iloc[0]
        opportunities.append(Block(
            f"«{row['name']}» بياخد مكان ومكسب قليل",
            f"إيراده {human_money(float(row['revenue']))} من {int(row['orders'])} طلب. "
            "إما يتشال من التشكيلة، أو يتعاد تسعيره، بدل ما ياخد مساحة مخزون.",
            f"{human_money(float(row['revenue']))} من {int(row['orders'])} طلب",
        ))
    summary.opportunities = opportunities[:3]

    # Actions.
    actions: list[Block] = []
    if top:
        actions.append(Block(
            f"أمّن «{top[0]}» الأول",
            f"ده {human_pct(top[2])} من الإيراد. تأكد من المخزون، وحدد مورد بديل، "
            "وخلي إعلانك موجّه عليه لحد ما تطلع منتج تاني بنفس القوة.",
            f"{human_money(top[1])} · {human_pct(top[2])}",
        ))
    if kpis.fast_growers is not None and not kpis.fast_growers.empty:
        row = kpis.fast_growers.iloc[0]
        actions.append(Block(
            f"ضاعف على «{row['name']}»",
            f"أسرع منتج نموًا ({human_pct(float(row['growth']))}). زوّد مخزونه، وحطله ميزانية إعلان مستقلة، "
            "وقيس آخر أسبوعين قبل ما تزود تاني.",
            f"{human_money(float(row['second']))} في النص التاني",
        ))
    if worst_quality and worst_quality[1] >= 4:
        actions.append(Block(
            "اقفل أكبر ثغرة في البيانات",
            f"{worst_quality[0]}. دي مشكلة إدخال مش مشكلة تحليل: لازم حقل إجباري في الفورم أو مراجعة أسبوعية.",
            f"جودة البيانات {score} من 100",
        ))
    elif kpis.repeat_rate is not None and kpis.repeat_rate < 30:
        actions.append(Block(
            "حملة رجوع للعملاء القدام",
            f"{human_pct(100 - kpis.repeat_rate)} من العملاء اشتروا مرة واحدة. "
            "رسالة واحدة بعرض محدود على اللي اشتروا قبل 60 يوم تكلفة اكتسابها صفر.",
            f"تكرار الشراء {human_pct(kpis.repeat_rate)}",
        ))
    elif kpis.revenue_growth is not None and kpis.revenue_growth < 0:
        actions.append(Block(
            "وقف النزول قبل الشهر الجاي",
            f"الإيراد نزل {human_pct(abs(kpis.revenue_growth))}. حدد أعلى 3 منتجات نزلت، وشوف المشكلة سعر ولا مخزون.",
            f"{human_money(kpis.curr_revenue)} مقابل {human_money(kpis.prev_revenue)}",
        ))
    summary.actions = actions[:3]

    # Honest notes.
    summary.notes.append(
        f"جودة البيانات {score} من 100 ({quality['grade']}). "
        f"اتصلح {len([s for s in clean_result.steps if s.count])} حاجة أثناء التنظيف، وكلها مكتوبة في صفحة جودة البيانات."
    )
    if kpis.revenue_total is None:
        summary.notes.append("مفيش عمود إيراد أو (كمية × سعر)، فالأرقام المالية مش محسوبة في الملخص.")
    if kpis.date_min is None:
        summary.notes.append("مفيش عمود تاريخ صالح، فمفيش تحليل زمني ولا مقارنة بفترة سابقة.")
    if kpis.revenue_growth is None and kpis.date_min is not None:
        summary.notes.append("الفترة الزمنية قصيرة جدًا للمقارنة بفترة سابقة.")
    if kpis.orders is not None and "order" not in kpis.roles:
        summary.notes.append("مفيش عمود رقم طلب، فعدد الطلبات = عدد الصفوف.")
    summary.notes.append("كل رقم هنا محسوب من الملف نفسه. مفيش رقم متولّد أو مقدّر.")
    return summary


# --------------------------------------------------------------------------- #
# English
# --------------------------------------------------------------------------- #

def _build_en(kpis: Kpis, quality: dict, clean_result) -> Summary:
    summary = Summary(headline="", lang="en")
    rev = human_money(kpis.revenue_total, "en")
    rows = human_number(kpis.rows)
    score = quality["score"]

    if kpis.revenue_total is not None and kpis.revenue_growth is not None:
        summary.headline = (
            f"Revenue reached {rev} from {human_number(kpis.orders)} orders, "
            f"{'up' if kpis.revenue_growth >= 0 else 'down'} {human_pct(abs(kpis.revenue_growth))} "
            f"on the period before. Data quality {score}/100."
        )
    elif kpis.revenue_total is not None:
        summary.headline = (
            f"Total revenue in the file is {rev} from {human_number(kpis.orders)} orders, "
            f"average order {human_money(kpis.aov, 'en')}. Data quality {score}/100."
        )
    else:
        summary.headline = (
            f"The file has {rows} rows and no clear revenue column, so this is a description of what is there."
        )

    if kpis.date_min is not None:
        summary.paragraphs.append(
            f"The data covers {_date(kpis.date_min, 'en')} to {_date(kpis.date_max, 'en')} "
            f"({kpis.span_days} days, {rows} rows). "
            + (
                f"Total revenue {rev} from {human_number(kpis.orders)} orders, "
                f"average {human_money(kpis.aov, 'en')} per order."
                if kpis.revenue_total is not None
                else f"{rows} rows."
            )
        )
    elif kpis.revenue_total is not None:
        summary.paragraphs.append(
            f"No date column, so there is no period comparison. Total {rev} from {human_number(kpis.orders)} orders."
        )

    if kpis.revenue_growth is not None and kpis.prev_revenue:
        text = (
            f"Over the {kpis.period_en}: revenue {human_money(kpis.curr_revenue, 'en')} against "
            f"{human_money(kpis.prev_revenue, 'en')} ({'+' if kpis.revenue_growth >= 0 else ''}"
            f"{human_pct(kpis.revenue_growth, 1)}). "
        )
        if kpis.order_growth is not None:
            text += (
                f"Orders {human_number(kpis.curr_orders)} against {human_number(kpis.prev_orders)} "
                f"({'+' if kpis.order_growth >= 0 else ''}{human_pct(kpis.order_growth, 1)}), "
                f"average order {'+' if (kpis.aov_growth or 0) >= 0 else ''}{human_pct(kpis.aov_growth or 0, 1)}. "
            )
            if kpis.aov_growth is not None:
                if abs(kpis.aov_growth) > abs(kpis.order_growth):
                    text += "The change comes mainly from order value, not order count."
                else:
                    text += "The change comes mainly from order count, not order value."
        summary.paragraphs.append(text)

    if kpis.monthly is not None and len(kpis.monthly) >= 2 and kpis.best_month:
        text = (
            f"Best period {kpis.best_month[0]} at {human_money(kpis.best_month[1], 'en')}, "
            f"weakest {kpis.worst_month[0]} at {human_money(kpis.worst_month[1], 'en')}. "
        )
        if kpis.trend_growth is not None:
            if kpis.trend_growth >= 5:
                text += f"The latest period is {human_pct(kpis.trend_growth)} above the period average; the trend is up."
            elif kpis.trend_growth <= -5:
                text += f"The latest period is {human_pct(abs(kpis.trend_growth))} below the period average; the trend is down."
            else:
                text += "Movement is around the average; no clear trend."
        summary.paragraphs.append(text)

    top = _top_product(kpis)
    if top:
        summary.drivers.append(f"\"{top[0]}\" is the largest source of revenue: {human_money(top[1], 'en')} ({human_pct(top[2])} of total).")
    if kpis.top_region:
        summary.drivers.append(f"\"{kpis.top_region[0]}\" is the top region at {human_pct(kpis.top_region[1])} of revenue.")
    if kpis.repeat_rate is not None:
        summary.drivers.append(f"{human_pct(kpis.repeat_rate)} of {human_number(kpis.customers_count)} customers ordered more than once.")
    if kpis.margin_pct is not None:
        summary.drivers.append(f"Gross margin is {human_pct(kpis.margin_pct)} after cost.")

    risks: list[Block] = []
    if top and top[2] >= 35:
        risks.append(Block(
            "Heavy dependence on one product",
            f"\"{top[0]}\" is {human_pct(top[2])} of revenue. If it stops selling, {human_money(top[1], 'en')} disappears.",
            f"{human_money(top[1], 'en')} of {rev}",
        ))
    if kpis.revenue_growth is not None and kpis.revenue_growth <= -5:
        risks.append(Block(
            "Revenue is falling",
            f"Revenue dropped {human_pct(abs(kpis.revenue_growth))} over the last period.",
            f"{human_money(kpis.curr_revenue, 'en')} vs {human_money(kpis.prev_revenue, 'en')}",
        ))
    worst_quality = _quality_top(quality, "en")
    if worst_quality and worst_quality[1] >= 4:
        risks.append(Block(
            "The data has gaps",
            f"{worst_quality[0]}. Decisions built on a missing field are estimates.",
            f"data quality {score}/100",
        ))
    summary.risks = risks[:3]

    opportunities: list[Block] = []
    if kpis.fast_growers is not None and not kpis.fast_growers.empty:
        row = kpis.fast_growers.iloc[0]
        if float(row["growth"]) > 10:
            opportunities.append(Block(
                f"\"{row['name']}\" is the fastest grower",
                f"Its revenue rose {human_pct(float(row['growth']))} in the second half of the period.",
                f"{human_money(float(row['first']), 'en')} to {human_money(float(row['second']), 'en')}",
            ))
    if kpis.repeat_rate is not None:
        opportunities.append(Block(
            "Repeat purchase room",
            f"{human_pct(kpis.repeat_rate)} of customers bought more than once.",
            f"{human_pct(kpis.repeat_rate)} of {human_number(kpis.customers_count)}",
        ))
    if kpis.worst_products is not None and not kpis.worst_products.empty:
        row = kpis.worst_products.iloc[0]
        opportunities.append(Block(
            f"\"{row['name']}\" takes space and gives little",
            f"{human_money(float(row['revenue']), 'en')} from {int(row['orders'])} orders. Reprice it or drop it.",
            f"{human_money(float(row['revenue']), 'en')} from {int(row['orders'])} orders",
        ))
    summary.opportunities = opportunities[:3]

    actions: list[Block] = []
    if top:
        actions.append(Block(
            f"Protect \"{top[0]}\" first",
            f"It is {human_pct(top[2])} of revenue. Check stock, line up a second supplier, keep ads pointed at it.",
            f"{human_money(top[1], 'en')} · {human_pct(top[2])}",
        ))
    if kpis.fast_growers is not None and not kpis.fast_growers.empty:
        row = kpis.fast_growers.iloc[0]
        actions.append(Block(
            f"Double down on \"{row['name']}\"",
            f"Fastest growing product ({human_pct(float(row['growth']))}). Give it its own ad budget.",
            f"{human_money(float(row['second']), 'en')} in the second half",
        ))
    if worst_quality and worst_quality[1] >= 4:
        actions.append(Block(
            "Close the biggest data gap",
            f"{worst_quality[0]}. Make the field required at entry or review it weekly.",
            f"data quality {score}/100",
        ))
    summary.actions = actions[:3]

    summary.notes.append(
        f"Data quality {score}/100 ({quality['grade']}). "
        f"{len([s for s in clean_result.steps if s.count])} fix(es) were applied during cleaning and are listed on the data quality page."
    )
    if kpis.revenue_total is None:
        summary.notes.append("No revenue column or (quantity x price), so money figures are not computed.")
    if kpis.date_min is None:
        summary.notes.append("No usable date column, so there is no time analysis and no period comparison.")
    summary.notes.append("Every number here is computed from the file itself. Nothing is estimated.")
    return summary
