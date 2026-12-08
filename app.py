"""AI Data Consultant — Phase 1 + 2 + 3 app.

Run it:
    streamlit run app.py

Upload an Excel or CSV file: the app cleans it, profiles it, works out the KPIs,
draws a dashboard and writes an Arabic executive summary. No configuration and no
key needed, and the analysis works without an account.

Phase 3 adds optional accounts (email + password, hashed with PBKDF2) and saved
projects on top of the same analysis engine. The UI only ever talks to
`adc.service`, which is the backend boundary: the same calls back `backend_api.py`
for any other front end.
"""

from __future__ import annotations

import html
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from adc import (
    alerts as alert_mod,
    anomalies as anomaly_mod,
    charts,
    clean as clean_mod,
    detect,
    export,
    forecast as forecast_mod,
    ingest,
    kpis as kpi_mod,
    llm,
    profile,
    scenario as scenario_mod,
    summary as summary_mod,
)
from adc import director, orgs, plugins, service
from adc.pipeline import analyze  # noqa: E402
from adc.textutil import human_money, human_number, human_pct

APP_DIR = Path(__file__).resolve().parent
DEMO_XLSX = APP_DIR / "data" / "demo_sales.xlsx"
DEMO_CSV = APP_DIR / "data" / "demo_sales.csv"

st.set_page_config(
    page_title="AI Data Consultant",
    page_icon="📊",
    layout="wide",
    initial_sidebar_state="auto",
)

TEXTS = {
    "ar": {
        "app_title": "مستشار البيانات",
        "app_kicker": "AI DATA CONSULTANT",
        "app_sub": "ارفع ملف الإكسل أو الـCSV، وخد تحليل كامل وملخص تنفيذي بالعربي — من غير أي إعداد.",
        "upload_label": "ارفع ملف البيانات (Excel أو CSV أو JSON)",
        "upload_limit": "أقصى حجم للملف 10 ميجا. لو ملفك أكبر، قسّمه على أكتر من ملف.",
        "demo_btn": "جرّب على بيانات تجريبية",
        "demo_hint": "سنة كاملة من مبيعات متجر: 2,000 صف فيها مشاكل مقصودة، عشان تشوف التنظيف والتحليل شغالين.",
        "how_title": "إزاي بيشتغل",
        "step1_t": "ارفع الملف",
        "step1_d": "Excel أو CSV أو JSON. أي شكل، وأي أسماء أعمدة عربية أو إنجليزية.",
        "step2_t": "البرنامج ينضّف ويحلّل لوحده",
        "step2_d": "يصلّح الأنواع، يشيل التكرار، يوحّد الأسماء، ويحسب المؤشرات.",
        "step3_t": "تقرير جاهز",
        "step3_d": "داشبورد + ملخص تنفيذي بالعربي + ملف Excel وPDF.",
        "privacy": "بياناتك بتتحلل على السيرفر وبس. مفيش صف بيتبعت لأي جهة تانية.",
        "settings": "الإعدادات",
        "language": "اللغة",
        "llm_title": "صياغة بالذكاء الاصطناعي (اختياري)",
        "llm_off": "مقفول. النسخة الأولى بتكتب الملخص من الأرقام نفسها، من غير أي مفتاح مدفوع.",
        "new_file": "تحليل ملف تاني",
        "file": "الملف",
        "sheet": "الشيت",
        "quality": "جودة البيانات",
        "business": "نوع النشاط",
        "rows": "صف",
        "cols": "عمود",
        "tabs": ["الملخص التنفيذي", "لوحة المؤشرات", "التوقعات", "التنبيهات والشذوذ", "السيناريوهات", "جودة البيانات", "البيانات", "التصدير", "الإضافات"],
        "days": "يوم",
        "fc_title": "توقعات الإيراد",
        "fc_hint": "توقع للـ30 والـ90 يوم الجايين، بطريقة مكتوبة ومدى واضح — عشان تعرف توعد بإيه ومتوعدش بإيه.",
        "fc_horizon": "المدة",
        "fc_expected": "الإيراد المتوقع",
        "fc_band": "المدى المتوقع",
        "fc_from": "من",
        "fc_to": "إلى",
        "fc_band_hint": "8 من 10 توقعات زي دي بتقع جوه المدى",
        "fc_mape": "خطأ الاختبار",
        "fc_windows": "نافذة اختبار على بيانات قديمة",
        "fc_orders": "الأوردرات المتوقعة",
        "fc_method": "طريقة الحساب",
        "fc_caveat": "الخطأ عالي لأن الشهور في الملف بتتقلب جامد. خد التوقع كمدى مش كوعد.",
        "fc_no_horizon": "المدة دي مش ممكنة بالبيانات الحالية — محتاج تاريخ أطول.",
        "al_title": "التنبيهات",
        "al_hint": "أهم الحاجات اللي محتاجة قرار دلوقتي، مرتبة بالمبلغ اللي وراها.",
        "al_action": "الخطوة",
        "al_empty": "مفيش تنبيهات كبيرة — الأرقام ماشية كويس.",
        "an_title": "الشذوذ",
        "an_hint": "أيام ومعاملات وأصناف شكلها غريب، وليه.",
        "an_empty": "مفيش شذوذ واضح في البيانات دي.",
        "sc_title": "السيناريوهات",
        "sc_hint": "جرّب القرار قبل ما تعمله. كل سيناريو بيقول الافتراض اللي قايم عليه، وتقدر تعدّله بنفسك.",
        "sc_now": "دلوقتي",
        "sc_after": "بعد السيناريو",
        "sc_revenue": "الإيراد",
        "sc_profit": "الربح",
        "sc_margin": "الهامش",
        "sc_assumption": "الافتراض",
        "sc_marketing": "لو زوّدت التسويق",
        "sc_price": "لو رفعت الأسعار",
        "sc_slow": "لو قطعت الأصناف البطيئة",
        "sc_spend": "الإنفاق التسويقي الإضافي في الشهر (ج.م)",
        "sc_elasticity_ads": "كل 1% إنفاق بيجيب كام % أوردرات",
        "sc_elasticity_price": "مرونة السعر: كل 1% زيادة سعر بتنقّص الكمية كام %",
        "sc_cutoff": "نسبة الأصناف اللي هتتشال %",
        "sc_delta": "نسبة التغيير %",
        "sc_base": "الأرقام مبنية على",
        "risks": "أهم المخاطر",
        "opps": "أهم الفرص",
        "actions": "القرارات المقترحة",
        "drivers": "إيه اللي بيحرّك الأرقام",
        "notes": "ملاحظات على البيانات",
        "evidence": "الدليل",
        "dashboard_title": "لوحة المؤشرات",
        "quality_title": "جودة البيانات",
        "score": "الدرجة",
        "reasons": "الأسباب",
        "cleaning": "سجل التنظيف",
        "cleaning_hint": "كل حاجة البرنامج عملها في الملف، بالعدد.",
        "columns_profile": "ملف الأعمدة",
        "data_title": "البيانات بعد التنظيف",
        "data_hint": "أول 200 صف. الملف كامل في صفحة التصدير.",
        "plugins_hint": "إضافات بتشتغل على نفس الملف وتطلّع نتيجة جاهزة. كل إضافة بتقول لو الملف ناقصه عمود تحتاجه.",
        "download_clean": "تحميل البيانات النظيفة (CSV)",
        "export_title": "التصدير",
        "export_hint": "التقرير ده هو اللي تبعته للعميل أو للمدير.",
        "download_excel": "تحميل تقرير Excel",
        "download_pdf": "تحميل التقرير التنفيذي (PDF)",
        "excel_what": "الملف فيه: الملخص التنفيذي، المؤشرات، أفضل المنتجات والعملاء، جودة البيانات، البيانات النظيفة، وسجل التنظيف.",
        "pdf_what": "التقرير التنفيذي: صفحة واحدة فيها الأرقام والمخاطر والفرص والقرارات، وبعدها ملحق الجودة.",
        "csv_what": "البيانات بعد التنظيف والتوحيد، جاهزة تتحط في أي أداة تانية.",
        "preparing": "بيجهّز التقارير…",
        "error": "مش قادر أقرأ الملف",
        "col_profile_note": "نوع كل عمود ونسبة الناقص فيه.",
        "empty_note": "مفيش عمود تاريخ أو عمود إيراد في الملف، فهنعرض اللي نقدر نحسبه بس.",
        "change_file": "اختيار ملف",
        "source_demo": "بيانات تجريبية",
        "public_note": "الملف اللي ترفعه بيتحلل على السيرفر في الجلسة دي. مفيش حاجة بتتخزن إلا لو انت حفظتها في حسابك.",
    },
    "en": {
        "app_title": "AI Data Consultant",
        "app_kicker": "AI DATA CONSULTANT",
        "app_sub": "Upload an Excel or CSV file and get a full analysis with an executive summary. Zero configuration.",
        "upload_label": "Upload your data (Excel, CSV or JSON)",
        "upload_limit": "Maximum file size is 10 MB. If yours is bigger, split it into smaller files.",
        "demo_btn": "Try the demo data",
        "demo_hint": "A full year of shop sales: 2,000 rows with deliberate problems, so you can watch the cleaning work.",
        "how_title": "How it works",
        "step1_t": "Upload the file",
        "step1_d": "Excel, CSV or JSON. Any shape, Arabic or English column names.",
        "step2_t": "It cleans and analyses by itself",
        "step2_d": "Fixes types, removes duplicates, merges names, computes the KPIs.",
        "step3_t": "A finished report",
        "step3_d": "Dashboard + executive summary + Excel and PDF files.",
        "privacy": "Your data is processed on this machine. Nothing is sent anywhere.",
        "settings": "Settings",
        "language": "Language",
        "llm_title": "AI wording (optional)",
        "llm_off": "Off. The summary is written from the numbers themselves, with no paid key.",
        "new_file": "Analyse another file",
        "file": "File",
        "sheet": "Sheet",
        "quality": "Data quality",
        "business": "Business type",
        "rows": "rows",
        "cols": "columns",
        "tabs": ["Executive summary", "Dashboard", "Forecast", "Alerts & anomalies", "Scenarios", "Data quality", "Data", "Export", "Plugins"],
        "days": "days",
        "fc_title": "Revenue forecast",
        "fc_hint": "A 30 and 90 day projection, with the method written down and the range it comes with.",
        "fc_horizon": "Horizon",
        "fc_expected": "Expected revenue",
        "fc_band": "Expected range",
        "fc_from": "from",
        "fc_to": "to",
        "fc_band_hint": "8 out of 10 forecasts like this land inside it",
        "fc_mape": "Backtest error",
        "fc_windows": "backtest windows on older data",
        "fc_orders": "Expected orders",
        "fc_method": "How it is computed",
        "fc_caveat": "The error is high because the months in this file swing hard. Read the forecast as a range, not a promise.",
        "fc_no_horizon": "This horizon is not possible with the current history.",
        "al_title": "Alerts",
        "al_hint": "The things that need a decision now, ranked by the money behind them.",
        "al_action": "Action",
        "al_empty": "No large alerts: the numbers are moving well.",
        "an_title": "Anomalies",
        "an_hint": "Days, transactions and products that look odd, and why.",
        "an_empty": "No clear anomalies in this data.",
        "sc_title": "Scenarios",
        "sc_hint": "Try a decision before you make it. Every scenario states the assumption it rests on, and you can change it.",
        "sc_now": "Now",
        "sc_after": "After",
        "sc_revenue": "Revenue",
        "sc_profit": "Profit",
        "sc_margin": "Margin",
        "sc_assumption": "Assumption",
        "sc_marketing": "If you spend more on marketing",
        "sc_price": "If you raise prices",
        "sc_slow": "If you cut slow stock",
        "sc_spend": "Extra marketing spend per month",
        "sc_elasticity_ads": "Each 1% more spend brings how much % more orders",
        "sc_elasticity_price": "Price elasticity: each 1% higher price cuts volume by %",
        "sc_cutoff": "Share of products to drop %",
        "sc_delta": "Change %",
        "sc_base": "Built on",
        "risks": "Top risks",
        "opps": "Top opportunities",
        "actions": "Recommended actions",
        "drivers": "What moves the numbers",
        "notes": "Notes on the data",
        "evidence": "Evidence",
        "dashboard_title": "Dashboard",
        "quality_title": "Data quality",
        "score": "Score",
        "reasons": "Reasons",
        "cleaning": "Cleaning log",
        "cleaning_hint": "Everything the app did to the file, with counts.",
        "columns_profile": "Column profile",
        "data_title": "Cleaned data",
        "data_hint": "First 200 rows. The full file is on the export page.",
        "plugins_hint": "Add-ons that work on the same file and return a finished answer. Each one says which column it needs if the file lacks it.",
        "download_clean": "Download cleaned data (CSV)",
        "export_title": "Export",
        "export_hint": "This is the file you send to a client or a manager.",
        "download_excel": "Download Excel report",
        "download_pdf": "Download executive report (PDF)",
        "excel_what": "Contains: executive summary, KPIs, top products and customers, data quality, cleaned data, cleaning log.",
        "pdf_what": "One page of numbers, risks, opportunities and decisions, then the quality appendix.",
        "csv_what": "The cleaned, standardised data, ready for any other tool.",
        "preparing": "Preparing the reports…",
        "error": "I could not read this file",
        "col_profile_note": "Each column's type and missing share.",
        "empty_note": "No date or revenue column, so only what can be computed is shown.",
        "change_file": "Choose a file",
        "source_demo": "Demo data",
        "public_note": "Your file is processed in this session only — nothing is stored on any server.",
    },
}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+Arabic:wght@400;500;600;700&display=swap');
html, body, [data-testid="stAppViewContainer"] { direction: %(direction)s; }
.stApp { background: #F5F7FA; }
[data-testid="stHeader"] { background: transparent; }
/* Keep the sidebar toggle: without it a phone (or a collapsed desktop) cannot
   reach My Projects, the company panel or the settings at all. */
[data-testid="stToolbarActions"], [data-testid="stMainMenu"] { display: none !important; }
[data-testid="stExpandSidebarButton"] { display: flex !important; opacity: 1 !important; }
footer { visibility: hidden; }
.block-container { padding-top: 2.2rem; padding-bottom: 3rem; max-width: 1280px; }
html, body, [data-testid="stAppViewContainer"], [data-testid="stSidebar"] {
  font-family: 'Noto Sans Arabic','Segoe UI',Tahoma,Arial,sans-serif;
}
[data-testid="stMarkdownContainer"] { text-align: %(align)s; }
[data-testid="stMarkdownContainer"] p { line-height: 1.85; }
section[data-testid="stSidebar"] { background: #FFFFFF; overflow: hidden; }
section[data-testid="stSidebar"]:not([data-collapsed="true"]):not([aria-expanded="false"]) {
  border-inline-start: 1px solid #E5E7EB;
}
/* A collapsed sidebar is a 1px section with its own border. Left alone it paints a
   grey hairline over the page, so it takes no width, no border and no background. */
section[data-testid="stSidebar"][data-collapsed="true"],
section[data-testid="stSidebar"][aria-expanded="false"] {
  width: 0 !important; min-width: 0 !important; max-width: 0 !important;
  border: 0 !important; box-shadow: none !important; background: transparent !important;
}
section[data-testid="stSidebar"][data-collapsed="true"] [data-testid="stSidebarContent"],
section[data-testid="stSidebar"][aria-expanded="false"] [data-testid="stSidebarContent"] {
  display: none !important;
}
[data-testid="stSidebarContent"] { overflow-y: auto; overflow-x: hidden; }
@media (max-width: 640px) {
  [data-testid="stTabs"] [data-baseweb="tab-list"] { gap: 0; }
  [data-testid="stTabs"] [data-baseweb="tab"] { padding: 6px 7px; font-size: 12px; }
  [data-testid="stTabs"] [data-baseweb="tab"] p { font-size: 12px; }
  /* The uploader's own "10MB per file • types" line is nowrap and gets cut off on a phone. */
  [data-testid="stFileUploaderDropzoneInstructions"] { font-size: 12px; }
  [data-testid="stFileUploaderDropzoneInstructions"] span { white-space: normal !important; }
  [data-testid="stFileUploaderDropzone"] { flex-wrap: wrap; row-gap: 6px; }
}
section[data-testid="stSidebar"] .block-container { padding-top: 1.4rem; }
h1, h2, h3, h4 { font-family: inherit; letter-spacing: 0; }
.hero {
  background: linear-gradient(135deg,#0F766E 0%%,#0B5B55 100%%);
  color: #FFFFFF; padding: 32px 34px; border-radius: 20px; margin-bottom: 20px;
}
.hero .kicker { font-size: 11px; letter-spacing: 2.6px; color: #99F6E4; font-weight: 600; }
.hero h1 { color: #FFFFFF; font-size: 32px; margin: 8px 0 10px; font-weight: 700; }
.hero p { color: #D1FAE5; font-size: 15px; margin: 0; line-height: 1.9; max-width: 720px; }
.hero .note { margin-top: 14px; font-size: 12.5px; color: #A7F3D0; background: rgba(255,255,255,0.10); padding: 7px 12px; border-radius: 8px; display: inline-block; }
.tgap { height: 26px; }
.tgap.tall { height: 40px; }
.feature { background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 16px; padding: 16px 18px; height: 100%%; }
.feature .n {
  width: 28px; height: 28px; border-radius: 9px; background: #F0FDFA; color: #0F766E;
  font-weight: 700; display: flex; align-items: center; justify-content: center; margin-bottom: 9px;
}
.feature .t { font-weight: 700; font-size: 14px; color: #111827; margin-bottom: 5px; }
.feature .d { font-size: 12.5px; color: #6B7280; line-height: 1.8; }
.kpi-grid { display: grid; gap: 11px; margin: 4px 0 10px; }
@media (max-width: 900px) { .kpi-grid { grid-template-columns: repeat(2, minmax(0,1fr)) !important; } }
@media (max-width: 480px) {
  .kpi-value { font-size: 19px; }
  .delta { font-size: 10.5px; padding: 1px 6px; }
}
.kpi { background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 14px; padding: 14px 16px; }
.kpi-label { font-size: 12.5px; color: #6B7280; }
.kpi-value { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; font-size: 23px; font-weight: 700; color: #111827; margin-top: 2px; line-height: 1.4; }
.kpi-num { white-space: nowrap; }
.kpi-num.long { white-space: normal; font-size: 15px; line-height: 1.8; }
.kpi-hint { font-size: 10.8px; color: #9CA3AF; margin-top: 4px; }
.delta { font-size: 11.5px; font-weight: 600; padding: 2px 7px; border-radius: 999px; margin-inline-start: 5px; vertical-align: middle; white-space: nowrap; }
.delta.up { background: #DCFCE7; color: #15803D; }
.delta.down { background: #FEE2E2; color: #B91C1C; }
.headline {
  background: #FFFFFF; border: 1px solid #E5E7EB; border-inline-start: 6px solid #0F766E;
  border-radius: 14px; padding: 18px 22px; font-size: 18px; line-height: 1.95; color: #0F172A; font-weight: 600;
}
.block-card { background: #FFFFFF; border: 1px solid #E5E7EB; border-radius: 14px; padding: 14px 16px; margin-bottom: 10px; border-inline-start: 5px solid #0F766E; }
.block-card.risk { border-inline-start-color: #DC2626; }
.block-card.opp { border-inline-start-color: #0F766E; }
.block-card.act { border-inline-start-color: #1D4ED8; }
.block-title { font-weight: 700; font-size: 14px; color: #111827; margin-bottom: 6px; }
.block-title .num {
  display: inline-block; width: 20px; height: 20px; border-radius: 6px; background: #F1F5F9;
  color: #475569; font-size: 11px; text-align: center; line-height: 20px; margin-inline-end: 7px; font-weight: 600;
}
.block-detail { font-size: 13px; line-height: 1.9; color: #374151; }
.block-ev { margin-top: 8px; font-size: 11px; color: #6B7280; background: #F8FAFC; border-radius: 8px; padding: 5px 9px; }
.chip { display: inline-block; padding: 4px 11px; border-radius: 999px; font-size: 11.8px; font-weight: 600; margin-inline-end: 5px; }
.chip.teal { background: #F0FDFA; color: #0F766E; border: 1px solid #99F6E4; }
.chip.amber { background: #FFFBEB; color: #B45309; border: 1px solid #FDE68A; }
.chip.gray { background: #F8FAFC; color: #475569; border: 1px solid #E2E8F0; }
.section-title { font-size: 16px; font-weight: 700; color: #0F172A; margin: 16px 0 10px; }
.section-title span { display: inline-block; width: 4px; height: 16px; background: #0F766E; border-radius: 2px; margin-inline-end: 9px; vertical-align: -2px; }
.meta { font-size: 12.5px; color: #6B7280; }
.stButton > button { border-radius: 10px; font-weight: 600; }
div[data-testid="stDownloadButton"] > button { border-radius: 10px; font-weight: 600; }
[data-testid="stFileUploaderDropzone"] { border-radius: 14px; border: 1.5px dashed #99F6E4; background: #FFFFFF; }
[data-testid="stSidebar"] hr { margin: 12px 0; }
</style>
"""


def inject_css(rtl: bool) -> None:
    st.markdown(
        CSS % {"direction": "rtl" if rtl else "ltr", "align": "right" if rtl else "left"},
        unsafe_allow_html=True,
    )


def kpi_grid(rows: list[dict], limit: int = 8) -> None:
    rows = rows[:limit]
    if not rows:
        return
    count = len(rows)
    columns = 4 if count % 4 == 0 else (3 if count % 3 == 0 else 4)
    cards = []
    for row in rows:
        chip = ""
        delta = row.get("delta")
        if delta is not None:
            direction = "up" if delta >= 0 else "down"
            arrow = "▲" if delta >= 0 else "▼"
            chip = f'<span class="delta {direction}">{arrow} {abs(delta):.1f}%</span>'
        num_class = " long" if len(str(row.get("value", ""))) > 16 else ""
        cards.append(
            f'<div class="kpi"><div class="kpi-label">{html.escape(row["label"])}</div>'
            f'<div class="kpi-value"><span class="kpi-num{num_class}">{html.escape(row["value"])}</span> {chip}</div>'
            f'<div class="kpi-hint">{html.escape(row["hint"])}</div></div>'
        )
    st.markdown(
        f'<div class="kpi-grid" style="grid-template-columns:repeat({columns},minmax(0,1fr))">'
        + "".join(cards)
        + "</div>",
        unsafe_allow_html=True,
    )


def block_card(kind: str, index: int, block, evidence_label: str) -> None:
    st.markdown(
        f'<div class="block-card {kind}">'
        f'<div class="block-title"><span class="num">{index}</span>{html.escape(block.title)}</div>'
        f'<div class="block-detail">{html.escape(block.detail)}</div>'
        f'<div class="block-ev">{html.escape(evidence_label)}: {html.escape(block.evidence)}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def section(title: str) -> None:
    st.markdown(f'<div class="section-title"><span></span>{html.escape(title)}</div>', unsafe_allow_html=True)


def quality_gauge(score: int, lang: str) -> go.Figure:
    figure = go.Figure(
        go.Indicator(
            mode="gauge+number",
            value=score,
            number={"suffix": "", "font": {"size": 40, "color": "#0F172A"}},
            gauge={
                "shape": "angular",
                "axis": {"range": [0, 100], "tickwidth": 1, "tickcolor": "#CBD5E1"},
                "bar": {"color": "#0F766E", "thickness": 0.32},
                "bgcolor": "white",
                "borderwidth": 0,
                "steps": [
                    {"range": [0, 60], "color": "#FEE2E2"},
                    {"range": [60, 75], "color": "#FEF3C7"},
                    {"range": [75, 90], "color": "#D1FAE5"},
                    {"range": [90, 100], "color": "#A7F3D0"},
                ],
            },
        )
    )
    figure.update_layout(
        height=230,
        margin=dict(l=32, r=32, t=12, b=8),
        paper_bgcolor="rgba(0,0,0,0)",
        font=dict(family="Noto Sans Arabic, Segoe UI, Tahoma", size=12),
    )
    return figure


def hero(lang: str) -> None:
    T = TEXTS[lang]
    st.markdown(
        f'<div class="hero"><div class="kicker">{T["app_kicker"]}</div>'
        f"<h1>{html.escape(T['app_title'])}</h1>"
        f"<p>{html.escape(T['app_sub'])}</p>"
        f"<div class='note'>🔒 {html.escape(T['public_note'])}</div></div>",
        unsafe_allow_html=True,
    )


def empty_state(lang: str) -> None:
    T = TEXTS[lang]
    hero(lang)
    left, right = st.columns([1.6, 1])
    with left:
        uploaded = st.file_uploader(T["upload_label"], type=["xlsx", "xlsm", "xls", "csv", "txt", "json"], key="uploader")
        st.caption(T["upload_limit"])
    with right:
        st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
        if st.button(T["demo_btn"], type="primary", width="stretch"):
            path = DEMO_XLSX if DEMO_XLSX.exists() else DEMO_CSV
            st.session_state["pending"] = (path.read_bytes(), path.name, "المبيعات" if path.suffix == ".xlsx" else None, T["source_demo"])
            st.rerun()
        st.markdown(f"<div class='meta' style='margin-top:8px'>{html.escape(T['demo_hint'])}</div>", unsafe_allow_html=True)

    if uploaded is not None:
        st.session_state["pending"] = (uploaded.getvalue(), uploaded.name, None, uploaded.name)
        st.rerun()

    st.markdown("<div style='height:18px'></div>", unsafe_allow_html=True)
    section(T["how_title"])
    columns = st.columns(3)
    steps = [
        ("1", T["step1_t"], T["step1_d"]),
        ("2", T["step2_t"], T["step2_d"]),
        ("3", T["step3_t"], T["step3_d"]),
    ]
    for column, (number, title, detail) in zip(columns, steps):
        with column:
            st.markdown(
                f'<div class="feature"><div class="n">{number}</div>'
                f'<div class="t">{html.escape(title)}</div>'
                f'<div class="d">{html.escape(detail)}</div></div>',
                unsafe_allow_html=True,
            )
    st.markdown(
        f"<div class='meta' style='margin-top:18px'>🔒 {html.escape(T['privacy'])}</div>",
        unsafe_allow_html=True,
    )


def sidebar(lang: str) -> str:
    T = TEXTS[lang]
    with st.sidebar:
        st.markdown(
            f"<div style='font-size:11px;letter-spacing:2px;color:#0F766E;font-weight:700'>AI DATA CONSULTANT</div>"
            f"<div style='font-size:19px;font-weight:700;color:#111827;margin-bottom:2px'>{html.escape(T['app_title'])}</div>"
            f"<div class='meta'>{PHASE}</div>",
            unsafe_allow_html=True,
        )
        st.markdown("---")
        lang_choice = st.radio(T["language"], ["العربية", "English"], horizontal=True,
                               index=0 if lang == "ar" else 1, key="lang_radio")
        new_lang = "ar" if lang_choice == "العربية" else "en"
        account_block(new_lang)

        if "analysis" in st.session_state:
            st.markdown("---")
            if st.button(T["new_file"], width="stretch"):
                for key in ("analysis", "pending", "pdf", "xlsx", "uploader", "source"):
                    st.session_state.pop(key, None)
                st.rerun()

        st.markdown("---")
        with st.expander(T["settings"]):
            st.markdown(f"**{T['llm_title']}**")
            st.caption(T["llm_off"])
            st.toggle(T["llm_title"], value=False, disabled=not llm.available(), key="llm_toggle")

        st.markdown("---")
        st.markdown(f"<div class='meta'>🔒 {html.escape(T['privacy'])}</div>", unsafe_allow_html=True)
    return new_lang


def summary_tab(analysis: dict, lang: str) -> None:
    T = TEXTS[lang]
    summary = analysis["summary"]
    kpis = analysis["kpis"]

    st.markdown(f'<div class="headline">{html.escape(summary.headline)}</div>', unsafe_allow_html=True)
    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)

    kpi_grid(kpi_mod.kpi_rows(kpis, lang))
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)

    for paragraph in summary.paragraphs:
        st.markdown(
            f"<div style='background:#FFFFFF;border:1px solid #E5E7EB;border-radius:14px;"
            f"padding:16px 20px;margin-bottom:10px;font-size:14px;line-height:2;color:#374151'>"
            f"{html.escape(paragraph)}</div>",
            unsafe_allow_html=True,
        )

    if summary.drivers:
        section(T["drivers"])
        st.markdown(
            "<div style='background:#FFFFFF;border:1px solid #E5E7EB;border-radius:14px;padding:14px 20px'>"
            + "".join(
                f"<div style='font-size:13.5px;color:#374151;padding:5px 0'>• {html.escape(item)}</div>"
                for item in summary.drivers
            )
            + "</div>",
            unsafe_allow_html=True,
        )

    sections = ((T["risks"], summary.risks, "risk"), (T["opps"], summary.opportunities, "opp"), (T["actions"], summary.actions, "act"))
    columns = st.columns(3)
    for column, (title, blocks, kind) in zip(columns, sections):
        with column:
            section(title)
            if not blocks:
                st.markdown(f"<div class='meta'>{'مفيش حاجة واضحة' if lang == 'ar' else 'Nothing obvious'}</div>",
                            unsafe_allow_html=True)
            for index, block in enumerate(blocks, start=1):
                block_card(kind, index, block, T["evidence"])

    if summary.notes:
        section(T["notes"])
        st.markdown(
            "<div style='background:#F8FAFC;border:1px dashed #CBD5E1;border-radius:14px;padding:14px 20px'>"
            + "".join(
                f"<div style='font-size:12.8px;color:#475569;padding:4px 0'>• {html.escape(note)}</div>"
                for note in summary.notes
            )
            + "</div>",
            unsafe_allow_html=True,
        )


def dashboard_tab(analysis: dict, lang: str) -> None:
    T = TEXTS[lang]
    kpis = analysis["kpis"]
    frame = analysis["frame"]

    kpi_grid(kpi_mod.kpi_rows(kpis, lang))
    st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)

    trend = charts.trend_figure(kpis, lang)
    top = charts.top_products_figure(kpis, lang)
    left, right = st.columns([1.35, 1])
    if trend is not None:
        with left:
            st.plotly_chart(trend, width="stretch", config={"displayModeBar": False})
    if top is not None:
        with right:
            st.plotly_chart(top, width="stretch", config={"displayModeBar": False})

    pareto = charts.pareto_figure(kpis, lang)
    numeric_columns = [c for c in frame.columns if pd.api.types.is_numeric_dtype(frame[c])]
    distribution_column = kpis.roles.get("revenue") or kpis.roles.get("price") or (numeric_columns[0] if numeric_columns else None)
    distribution = charts.distribution_figure(frame, distribution_column, lang) if distribution_column else None
    left, right = st.columns([1.35, 1])
    if pareto is not None:
        with left:
            st.plotly_chart(pareto, width="stretch", config={"displayModeBar": False})
    if distribution is not None:
        with right:
            st.plotly_chart(distribution, width="stretch", config={"displayModeBar": False})

    regions = charts.regions_figure(kpis, lang)
    correlation = charts.correlation_figure(frame, lang)
    left, right = st.columns([1, 1.35])
    if regions is not None:
        with left:
            st.plotly_chart(regions, width="stretch", config={"displayModeBar": False})
    if correlation is not None:
        with right:
            st.plotly_chart(correlation, width="stretch", config={"displayModeBar": False})

    customers = charts.customers_figure(kpis, lang)
    if customers is not None:
        st.plotly_chart(customers, width="stretch", config={"displayModeBar": False})


def quality_tab(analysis: dict, lang: str) -> None:
    T = TEXTS[lang]
    quality = analysis["quality"]
    cleaned = analysis["cleaned"]

    left, right = st.columns([1, 1.5])
    with left:
        st.plotly_chart(quality_gauge(quality["score"], lang), width="stretch", config={"displayModeBar": False})
        st.markdown(
            f"<div style='text-align:center;font-size:15px;font-weight:700;color:#0F766E'>{html.escape(quality['grade'])}</div>",
            unsafe_allow_html=True,
        )
    with right:
        section(T["reasons"])
        rows = [
            {
                (T["reasons"] if lang == "ar" else "Reason"): deduction["ar"] if lang == "ar" else deduction["en"],
                ("خصم" if lang == "ar" else "Points"): f"-{deduction['points']}",
            }
            for deduction in quality["deductions"]
        ]
        if rows:
            st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
        else:
            st.markdown("<div class='meta'>—</div>", unsafe_allow_html=True)

    section(T["cleaning"])
    st.markdown(f"<div class='meta'>{html.escape(T['cleaning_hint'])}</div>", unsafe_allow_html=True)
    log_rows = [
        {
            ("الإجراء" if lang == "ar" else "Action"): step.ar if lang == "ar" else step.en,
            ("العدد" if lang == "ar" else "Count"): step.count,
        }
        for step in cleaned.steps
        if step.count
    ]
    if log_rows:
        st.dataframe(pd.DataFrame(log_rows), width="stretch", hide_index=True, height=min(420, 40 + 35 * len(log_rows)))

    section(T["columns_profile"])
    st.markdown("<div class='tgap'></div>", unsafe_allow_html=True)
    st.dataframe(profile.column_profile(analysis["frame"], lang), width="stretch", hide_index=True,
                 height=min(460, 40 + 35 * len(analysis["frame"].columns)))
    st.markdown(f"<div class='meta'>{html.escape(T['col_profile_note'])}</div>", unsafe_allow_html=True)


def data_tab(analysis: dict, lang: str) -> None:
    T = TEXTS[lang]
    frame = analysis["frame"]
    section(T["data_title"])
    st.markdown("<div class='tgap'></div>", unsafe_allow_html=True)
    st.dataframe(frame.head(200), width="stretch", height=460)
    st.markdown(f"<div class='meta'>{html.escape(T['data_hint'])}</div>", unsafe_allow_html=True)
    st.download_button(
        T["download_clean"],
        data=frame.to_csv(index=False).encode("utf-8-sig"),
        file_name="cleaned_data.csv",
        mime="text/csv",
    )


def export_tab(analysis: dict, lang: str) -> None:
    T = TEXTS[lang]
    section(T["export_title"])
    st.markdown(f"<div class='meta'>{html.escape(T['export_hint'])}</div>", unsafe_allow_html=True)
    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)

    if "xlsx" not in st.session_state or "pdf" not in st.session_state:
        with st.spinner(T["preparing"]):
            cleaned = analysis["cleaned"]
            roles = analysis["kpis"].roles
            base = analysis["scenario_base"]
            default_scenarios = [
                scenario_mod.marketing(base, roles, 20.0, 1.0, 0.0, lang),
                scenario_mod.pricing(base, roles, 10.0, -1.2, lang),
                scenario_mod.slow_stock(analysis["frame"], roles, base, 25.0, lang),
            ]
            st.session_state["xlsx"] = export.build_excel(
                analysis["frame"], analysis["kpis"], analysis["summary"], analysis["quality"], cleaned.steps, lang,
                forecast=analysis["forecast"], alerts=analysis["alerts"], anomalies=analysis["anomalies"],
                scenarios=default_scenarios,
            )
            st.session_state["pdf"] = export.build_pdf(
                analysis["kpis"], analysis["summary"], analysis["quality"], cleaned.steps, lang,
                forecast=analysis["forecast"], alerts=analysis["alerts"],
            )

    frame = analysis["frame"]
    excel_size = len(st.session_state["xlsx"]) / 1024
    pdf_size = len(st.session_state["pdf"]) / 1024
    csv_size = len(frame.to_csv(index=False).encode("utf-8-sig")) / 1024

    unit = "كيلوبايت" if lang == "ar" else "KB"
    cards = [
        ("📄", T["download_pdf"], T["pdf_what"], f"{pdf_size:,.0f} {unit}"),
        ("📊", T["download_excel"], T["excel_what"], f"{excel_size:,.0f} {unit}"),
        ("🗂️", T["download_clean"], T["csv_what"], f"{csv_size:,.0f} {unit}"),
    ]
    columns = st.columns(3)
    for column, (icon, title, detail, size) in zip(columns, cards):
        with column:
            st.markdown(
                f"<div class='feature'><div class='t'>{icon} {html.escape(title)}</div>"
                f"<div class='d'>{html.escape(detail)}</div>"
                f"<div class='meta' style='margin-top:8px'>{size}</div></div>",
                unsafe_allow_html=True,
            )

    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)
    left, middle, right = st.columns(3)
    with left:
        st.download_button(
            T["download_pdf"],
            data=st.session_state["pdf"],
            file_name="ai_data_consultant_report.pdf",
            mime="application/pdf",
            type="primary",
            width="stretch",
        )
    with middle:
        st.download_button(
            T["download_excel"],
            data=st.session_state["xlsx"],
            file_name="ai_data_consultant_report.xlsx",
            mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            width="stretch",
        )
    with right:
        st.download_button(
            T["download_clean"],
            data=frame.to_csv(index=False).encode("utf-8-sig"),
            file_name="cleaned_data.csv",
            mime="text/csv",
            width="stretch",
        )

    st.markdown(
        f"<div class='meta' style='margin-top:18px'>🔒 {html.escape(T['privacy'])}</div>",
        unsafe_allow_html=True,
    )



def _row(label: str, value: str, hint: str = "") -> dict:
    return {"label": label, "value": value, "delta": None, "hint": hint}


def forecast_tab(analysis: dict, lang: str) -> None:
    T = TEXTS[lang]
    fc = analysis["forecast"]
    section(T["fc_title"])
    st.markdown(f"<div class='meta'>{html.escape(T['fc_hint'])}</div>", unsafe_allow_html=True)
    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)
    if not fc.ok:
        st.info(fc.reason)
        return

    choice = st.radio(
        T["fc_horizon"], [30, 90], horizontal=True, label_visibility="collapsed",
        format_func=lambda value: f"{human_number(value, lang)} {T['days']}",
    )
    horizon = fc.horizons.get(int(choice))
    if horizon is None:
        st.info(T["fc_no_horizon"])
        return

    mape = "—" if horizon.mape is None else human_pct(horizon.mape)
    rows = [
        _row(T["fc_expected"], human_money(horizon.total, lang), f"{human_number(horizon.days, lang)} {T['days']}"),
        _row(T["fc_band"], f"{T['fc_from']} {human_money(horizon.low, lang)} {T['fc_to']} {human_money(horizon.high, lang)}",
             T["fc_band_hint"]),
        _row(T["fc_mape"], mape, f"{human_number(horizon.windows, lang)} {T['fc_windows']}"),
    ]
    order_horizon = fc.orders.get(int(choice))
    if order_horizon is not None:
        rows.append(_row(
            T["fc_orders"], human_number(int(round(order_horizon.total)), lang),
            f"{T['fc_from']} {human_number(int(round(order_horizon.low)), lang)} "
            f"{T['fc_to']} {human_number(int(round(order_horizon.high)), lang)}",
        ))
    kpi_grid(rows)

    figure = charts.forecast_figure(fc, int(choice), lang)
    if figure is not None:
        st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})

    method = fc.method_ar if lang == "ar" else fc.method_en
    st.markdown(
        f"<div style='background:#F0FDFA;border:1px solid #99F6E4;border-radius:14px;padding:14px 18px;"
        f"font-size:13px;line-height:1.9;color:#134E4A;margin-top:6px'>"
        f"<b>{html.escape(T['fc_method'])}:</b> {html.escape(method)}<br>"
        f"<span style='color:#0F766E'>{html.escape(T['fc_caveat'])}</span></div>",
        unsafe_allow_html=True,
    )


def alerts_tab(analysis: dict, lang: str) -> None:
    T = TEXTS[lang]
    alerts = analysis["alerts"]
    anomalies = analysis["anomalies"]

    section(T["al_title"])
    st.markdown(f"<div class='meta'>{html.escape(T['al_hint'])}</div>", unsafe_allow_html=True)
    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    if not alerts:
        st.info(T["al_empty"])
    for index, alert in enumerate(alerts, start=1):
        kind = "risk" if alert.kind in ("risk", "growth", "margin", "quality") else "act"
        st.markdown(
            f"<div class='block-card {kind}'>"
            f"<div class='block-title'><span class='num'>{index}</span>{html.escape(alert.title)}</div>"
            f"<div class='block-detail'>{html.escape(alert.detail)}</div>"
            f"<div class='block-ev'>{html.escape(T['al_action'])}: {html.escape(alert.action)}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )

    st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
    section(T["an_title"])
    st.markdown(f"<div class='meta'>{html.escape(T['an_hint'])}</div>", unsafe_allow_html=True)
    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
    if not anomalies:
        st.info(T["an_empty"])
        return
    level_order = {"day": 0, "transaction": 1, "product": 2, "region": 3}
    for anomaly in sorted(anomalies, key=lambda item: (level_order.get(item.level, 9), -item.severity)):
        st.markdown(
            f"<div style='background:#FFFFFF;border:1px solid #E5E7EB;border-right:4px solid #F59E0B;"
            f"border-radius:12px;padding:12px 16px;margin-bottom:8px'>"
            f"<div style='font-weight:700;font-size:14px;color:#111827'>{html.escape(anomaly.title)}</div>"
            f"<div style='font-size:13px;color:#4B5563;line-height:1.9;margin-top:4px'>{html.escape(anomaly.detail)}</div>"
            f"</div>",
            unsafe_allow_html=True,
        )


def _scenario_cards(scenario, lang: str, T: dict) -> None:
    before, after = scenario.before, scenario.after
    margin_before = "—" if before.get("margin") is None else human_pct(before["margin"])
    margin_after = "—" if after.get("margin") is None else human_pct(after["margin"])
    rows = [
        _row(f"{T['sc_revenue']} · {T['sc_now']}", human_money(before["revenue"], lang)),
        _row(f"{T['sc_revenue']} · {T['sc_after']}", human_money(after["revenue"], lang)),
        _row(f"{T['sc_profit']} · {T['sc_now']}", human_money(before["profit"], lang)),
        _row(f"{T['sc_profit']} · {T['sc_after']}", human_money(after["profit"], lang)),
        _row(f"{T['sc_margin']} · {T['sc_now']}", margin_before),
        _row(f"{T['sc_margin']} · {T['sc_after']}", margin_after),
    ]
    kpi_grid(rows)
    figure = charts.scenario_figure(scenario, lang)
    if figure is not None:
        st.plotly_chart(figure, width="stretch", config={"displayModeBar": False})
    st.markdown(
        f"<div style='background:#FFFBEB;border:1px solid #FDE68A;border-radius:14px;padding:13px 18px;"
        f"font-size:13px;line-height:1.9;color:#78350F;margin-bottom:6px'>"
        f"<b>{html.escape(T['sc_assumption'])}:</b> {html.escape(scenario.assumption)}"
        + (f"<br>{html.escape(scenario.note)}" if scenario.note else "")
        + "</div>",
        unsafe_allow_html=True,
    )


def scenarios_tab(analysis: dict, lang: str) -> None:
    T = TEXTS[lang]
    base = analysis["scenario_base"]
    roles = analysis["kpis"].roles
    section(T["sc_title"])
    st.markdown(
        f"<div class='meta'>{html.escape(T['sc_hint'])} · {html.escape(T['sc_base'])}: "
        f"{html.escape(analysis.get('scenario_label') or '')}</div>",
        unsafe_allow_html=True,
    )
    st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

    section(T["sc_marketing"])
    left, middle, right = st.columns(3)
    with left:
        delta = st.slider(T["sc_delta"], 0, 60, 20, step=5, key="mkt_delta")
    with middle:
        elasticity = st.slider(T["sc_elasticity_ads"], 0.0, 2.0, 1.0, step=0.1, key="mkt_el")
    with right:
        spend = st.number_input(T["sc_spend"], min_value=0, max_value=10_000_000, value=0, step=1000, key="mkt_spend")
    _scenario_cards(scenario_mod.marketing(base, roles, float(delta), float(elasticity), float(spend), lang), lang, T)

    section(T["sc_price"])
    left, right = st.columns(2)
    with left:
        price_delta = st.slider(T["sc_delta"], 0, 40, 10, step=1, key="price_delta")
    with right:
        price_el = st.slider(T["sc_elasticity_price"], -4.0, 0.0, -1.2, step=0.1, key="price_el")
    _scenario_cards(scenario_mod.pricing(base, roles, float(price_delta), float(price_el), lang), lang, T)

    section(T["sc_slow"])
    cutoff = st.slider(T["sc_cutoff"], 5, 50, 25, step=5, key="slow_cut")
    _scenario_cards(
        scenario_mod.slow_stock(analysis["frame"], roles, base, float(cutoff), lang), lang, T
    )


def analysis_view(analysis: dict, lang: str, source_label: str) -> None:
    T = TEXTS[lang]
    kpis = analysis["kpis"]
    quality = analysis["quality"]
    label_ar, description = detect.describe_business(analysis["business"], lang)

    left, right = st.columns([2.2, 1])
    with left:
        st.markdown(
            f"<div style='font-size:26px;font-weight:700;color:#0F172A;margin-bottom:2px'>{html.escape(T['app_title'])}</div>"
            f"<div class='meta'>{html.escape(source_label)} · {kpis.rows:,} {T['rows']} · "
            f"{analysis['frame'].shape[1]} {T['cols']}</div>",
            unsafe_allow_html=True,
        )
    with right:
        st.markdown(
            f"<div style='text-align:end;margin-top:6px'>"
            f"<span class='chip teal'>{html.escape(T['business'])}: {html.escape(label_ar)}</span>"
            f"<span class='chip {'amber' if quality['score'] < 75 else 'teal'}'>"
            f"{html.escape(T['quality'])} {quality['score']}/100</span></div>",
            unsafe_allow_html=True,
        )
    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)
    save_row(analysis, lang, source_label)

    tabs = st.tabs(T["tabs"])
    with tabs[0]:
        summary_tab(analysis, lang)
    with tabs[1]:
        dashboard_tab(analysis, lang)
    with tabs[2]:
        forecast_tab(analysis, lang)
    with tabs[3]:
        alerts_tab(analysis, lang)
    with tabs[4]:
        scenarios_tab(analysis, lang)
    with tabs[5]:
        quality_tab(analysis, lang)
    with tabs[6]:
        data_tab(analysis, lang)
    with tabs[7]:
        export_tab(analysis, lang)
    with tabs[8]:
        plugins_tab(analysis, lang)


def plugins_tab(analysis: dict, lang: str) -> None:
    T = TEXTS[lang]
    st.markdown(f"<div class='meta'>{html.escape(T['plugins_hint'])}</div>", unsafe_allow_html=True)
    results = plugins.run_all(analysis["frame"], analysis["kpis"].roles, lang)
    for result in results:
        section(result.title)
        if result.skipped:
            st.markdown(f"<div class='meta'>{html.escape(result.skipped)}</div>", unsafe_allow_html=True)
            continue
        kpi_grid(result.rows, limit=4)
        if result.note:
            st.markdown(
                f"<div class='meta' style='margin-top:10px'>{html.escape(result.note)}</div>",
                unsafe_allow_html=True,
            )
        if result.table is not None and not result.table.empty:
            st.markdown("<div class='tgap tall'></div>", unsafe_allow_html=True)
            st.dataframe(result.table, width="stretch", hide_index=True)


# --- Phase 3: accounts + saved projects --------------------------------------

PHASE = "Phase 3 · v2.16"
COOKIE_NAME = "adc_session"

T3 = {
    "ar": {
        "account": "الحساب",
        "hello": "أهلاً",
        "hint": "الحساب بيحفظ مشاريعك ويرجّعها في أي وقت. التحليل شغال من غيره عادي.",
        "login": "دخول",
        "signup": "حساب جديد",
        "email": "الإيميل",
        "password": "الباسورد",
        "name": "الاسم أو اسم المتجر",
        "do_login": "ادخل",
        "do_signup": "اعمل الحساب",
        "logout": "خروج",
        "projects": "مشاريعي",
        "save": "احفظ المشروع",
        "save_name": "اسم المشروع",
        "save_btn": "حفظ في حسابي",
        "saved": "المشروع اتحفظ في حسابك.",
        "need_login": "سجّل دخول من الشريط الجانبي عشان تحفظ المشروع في حسابك.",
        "empty": "مفيش مشاريع محفوظة لسه. ارفع ملف واحفظه، وهتلاقيه هنا في أي وقت.",
        "open": "افتح",
        "delete": "امسح",
        "back": "رجوع",
        "rows": "صف",
        "score": "جودة",
        "free_plan": "25 مشروع في الخطة المجانية",
        "company": "الشركة",
        "companies": "شركاتك",
        "company_hint": "الشغل بيتحفظ على الشركة، وكل الشركات معزولة عن بعض.",
        "members": "الأعضاء",
        "add_member": "ضيف عضو",
        "member_email": "إيميل العضو",
        "add_btn": "ضيف",
        "remove_member": "شيل",
        "make_admin": "خليه أدمن",
        "make_member": "خليه عضو",
        "enter_company": "ادخل",
        "new_company": "شركة جديدة",
        "company_name": "اسم الشركة",
        "create_company": "اعمل الشركة",
        "rename_company": "غيّر الاسم",
        "member_added": "العضو اتضاف للشركة.",
        "member_removed": "العضو اتشال من الشركة.",
        "company_created": "الشركة اتعملت.",
        "company_renamed": "اسم الشركة اتغير.",
        "role_owner": "صاحب الحساب",
        "role_admin": "أدمن",
        "role_member": "عضو",
        "only_admins": "إدارة الأعضاء والاسم للأدمن وصاحب الحساب بس.",
        "members_count": "أعضاء",
        "branding": "العلامة التجارية",
        "branding_hint": "الاسم واللون اللي عملاؤك بيشوفوه بدل اسم التطبيق.",
        "brand_name": "الاسم اللي العميل بيشوفه",
        "accent": "اللون (مثال #2563EB)",
        "logo_url": "لينك الشعار (اختياري)",
        "save_branding": "احفظ العلامة",
        "branding_saved": "العلامة التجارية اتحفظت.",
        "storage_note": "الحسابات والمشاريع متخزنة في قاعدة بيانات على السيرفر، وبتفضل موجودة بعد إعادة التشغيل ومن أي جهاز تدخل منه.",
        "director_run": "شغّل متابعة دلوقتي",
        "director_title": "المتابعة",
        "director_first": "دي أول متابعة: خزّنت لقطة الأرقام. المقارنة هتبدأ من المرة الجاية.",
        "director_none": "لسه مفيش متابعة للمشروع ده.",
        "director_note": "المتابعة بتقارن أرقام المشروع بآخر مرة اشتغلت، وبتقولك اللي اتغير. بتقترح ومش بتعدّل أي حاجة في بياناتك.",
    },
    "en": {
        "account": "Account",
        "hello": "Hello",
        "hint": "An account keeps your projects and brings them back any time. Analysis works without one.",
        "login": "Sign in",
        "signup": "New account",
        "email": "Email",
        "password": "Password",
        "name": "Your name or shop name",
        "do_login": "Sign in",
        "do_signup": "Create account",
        "logout": "Sign out",
        "projects": "My projects",
        "save": "Save project",
        "save_name": "Project name",
        "save_btn": "Save to my account",
        "saved": "Saved to your account.",
        "need_login": "Sign in from the sidebar to save this project to your account.",
        "empty": "No saved projects yet. Upload a file, save it, and it shows up here.",
        "open": "Open",
        "delete": "Delete",
        "back": "Back",
        "rows": "rows",
        "score": "quality",
        "free_plan": "Free plan: 25 projects",
        "company": "Company",
        "companies": "Your companies",
        "company_hint": "Work belongs to a company, and companies are walled off from each other.",
        "members": "Members",
        "add_member": "Add a member",
        "member_email": "Member email",
        "add_btn": "Add",
        "remove_member": "Remove",
        "make_admin": "Make admin",
        "make_member": "Make member",
        "enter_company": "Enter",
        "new_company": "New company",
        "company_name": "Company name",
        "create_company": "Create company",
        "rename_company": "Rename",
        "member_added": "Member added to the company.",
        "member_removed": "Member removed from the company.",
        "company_created": "Company created.",
        "company_renamed": "Company renamed.",
        "role_owner": "Owner",
        "role_admin": "Admin",
        "role_member": "Member",
        "only_admins": "Only an admin or the owner can manage members and the name.",
        "members_count": "members",
        "branding": "White-label",
        "branding_hint": "The name and colour your clients see instead of the app's own.",
        "brand_name": "Name your clients see",
        "accent": "Colour (e.g. #2563EB)",
        "logo_url": "Logo URL (optional)",
        "save_branding": "Save branding",
        "branding_saved": "Branding saved.",
        "storage_note": "Accounts and projects live in a database on the server and stay there after a restart, from any device you sign in on.",
        "director_run": "Run a check now",
        "director_title": "Check-in",
        "director_first": "First check-in: the numbers are stored as a baseline. Comparisons start next time.",
        "director_none": "No check-in for this project yet.",
        "director_note": "A check-in compares the project with its last run and says what changed. It suggests, and never edits your data.",
    },
}


def _cookie_controller():
    """كوكي الجلسة لو المكتبة متاحة، وإلا None (الجلسة بتفضل في التاب بس)."""
    try:
        from streamlit_cookies_controller import CookieController
    except Exception:
        return None
    try:
        return CookieController()
    except Exception:
        return None


def current_session(controller=None):
    """الجلسة الحالية: من session_state، أو من كوكي الجلسة لو المتصفح فتح التطبيق من جديد."""
    session = st.session_state.get("session")
    if session is not None and session.signed_in:
        return session
    if st.session_state.get("logged_out"):
        return st.session_state.setdefault("session", service.Session())
    token = None
    if controller is not None:
        try:
            token = controller.get(COOKIE_NAME)
        except Exception:
            token = None
    session = service.restore(token) if token else service.Session()
    if session.signed_in:
        st.session_state["session"] = session
    return session


def sync_cookie(controller, session) -> None:
    """يكتب توكن الجلسة في الكوكي مرة واحدة بعد الدخول، ويمسحها بعد الخروج."""
    if controller is None:
        return
    if st.session_state.pop("_cookie_remove", False):
        try:
            controller.remove(COOKIE_NAME)
        except Exception:
            pass
        st.session_state["_cookie_synced"] = None
    if session.signed_in and session.token and st.session_state.get("_cookie_synced") != session.token:
        try:
            controller.set(COOKIE_NAME, session.token, max_age=60 * 60 * 24 * 30)
        except Exception:
            pass
        st.session_state["_cookie_synced"] = session.token


def store_session(session) -> None:
    st.session_state["session"] = session
    st.session_state["logged_out"] = False


def end_session() -> None:
    session = st.session_state.get("session")
    if session is not None and session.token:
        service.logout(session.token)
    st.session_state["session"] = service.Session()
    st.session_state["logged_out"] = True
    st.session_state["_cookie_remove"] = True
    st.session_state.pop("view", None)


AR_MONTHS = ["يناير", "فبراير", "مارس", "أبريل", "مايو", "يونيو", "يوليو", "أغسطس", "سبتمبر", "أكتوبر", "نوفمبر", "ديسمبر"]
EN_MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def friendly_date(iso: str, lang: str) -> str:
    """تاريخ مقروء بدل الطابع الزمني، عشان العربي ما يقلبش الأرقام."""
    try:
        stamp = datetime.fromisoformat(iso)
    except Exception:
        return (iso or "")[:10]
    try:
        stamp = stamp.astimezone(ZoneInfo("Africa/Cairo"))
    except Exception:
        pass
    months = AR_MONTHS if lang == "ar" else EN_MONTHS
    return f"{stamp.day} {months[stamp.month - 1]} {stamp.year}"


def account_block(lang: str) -> None:
    T = T3[lang]
    session = current_session()
    st.markdown("---")
    if session.signed_in:
        st.markdown(
            f"<div style='font-weight:700;color:#111827'>{T['hello']} {html.escape(session.user.name)}</div>"
            f"<div class='meta'>{html.escape(session.user.email)} · {html.escape(T['free_plan'])}</div>",
            unsafe_allow_html=True,
        )
        role_label = T.get("role_" + (session.role or "member"), session.role or "")
        st.markdown(
            f"<div class='meta'>🏢 {html.escape(session.display_name or '')} · {html.escape(role_label)}</div>",
            unsafe_allow_html=True,
        )
        count = service.project_count(session)
        if st.button(f"📁 {T['projects']} ({count})", width="stretch", key="sb_projects"):
            st.session_state["view"] = "projects"
            st.rerun()
        if st.button(f"🏢 {T['company']}", width="stretch", key="sb_company"):
            st.session_state["view"] = "company"
            st.rerun()
        if st.button(T["logout"], width="stretch", key="sb_logout"):
            end_session()
            st.rerun()
        return

    with st.expander(T["account"], expanded=False):
        st.caption(T["hint"])
        if not service.storage_ok():
            st.caption(T["storage_note"])
        mode = st.radio(T["account"], [T["login"], T["signup"]], horizontal=True,
                        key="auth_mode", label_visibility="collapsed")
        email = st.text_input(T["email"], key="auth_email")
        password = st.text_input(T["password"], type="password", key="auth_password")
        name = ""
        if mode == T["signup"]:
            name = st.text_input(T["name"], key="auth_name")
        label = T["do_login"] if mode == T["login"] else T["do_signup"]
        if st.button(label, type="primary", width="stretch", key="auth_submit"):
            try:
                if mode == T["login"]:
                    session = service.login(email, password, lang)
                else:
                    session = service.signup(email, password, name, lang)
            except (service.AuthError, service.ProjectError) as error:
                st.error(error.message)
            else:
                store_session(session)
                st.rerun()


def save_row(analysis: dict, lang: str, source_label: str) -> None:
    T = T3[lang]
    session = current_session()
    source = st.session_state.get("source") or {}
    if not session.signed_in:
        st.markdown(f"<div class='meta'>💾 {html.escape(T['need_login'])}</div>", unsafe_allow_html=True)
        return
    with st.form("save_project_form", clear_on_submit=False):
        left, right = st.columns([3, 1])
        with left:
            default_name = (source_label or source.get("filename") or T["save_name"])[:80]
            name = st.text_input(T["save_name"], value=default_name, key="save_name_input")
        with right:
            st.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
            submitted = st.form_submit_button(T["save_btn"], type="primary")
        if submitted:
            kpis = analysis["kpis"]
            meta = {
                "rows": int(kpis.rows or 0),
                "score": int(analysis["quality"].get("score", 0)),
                "revenue": kpis.revenue_total,
                "business": analysis["business"],
                "lang": lang,
            }
            try:
                project = service.save_project(
                    session, name, source.get("raw", b""), source.get("filename", ""),
                    source.get("sheet"), meta, lang,
                )
            except (service.AuthError, service.ProjectError) as error:
                st.error(error.message)
            else:
                st.success(f"{T['saved']} ({project.name})")


def company_view(lang: str) -> None:
    """لوحة الشركة: الأعضاء والأدوار، وإضافة عضو، واسم الشركة، والتنقل بين الشركات."""
    T = T3[lang]
    session = current_session()
    if not session.signed_in:
        st.session_state.pop("view", None)
        st.rerun()
        return
    top = st.columns([4, 1])
    with top[0]:
        role_label = T.get("role_" + (session.role or "member"), session.role or "")
        st.markdown(
            f"<div style='font-size:26px;font-weight:700;color:{html.escape(session.accent or '#0F172A')};margin-bottom:2px'>🏢 "
            f"{html.escape(session.display_name or '')}</div>"
            f"<div class='meta'>{html.escape(role_label)} · {html.escape(session.user.email)}</div>",
            unsafe_allow_html=True,
        )
    with top[1]:
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        if st.button(T["back"], width="stretch", key="cmp_back"):
            st.session_state.pop("view", None)
            st.rerun()

    st.caption(T["company_hint"])
    st.markdown("---")
    st.markdown(f"#### {T['members']}")

    manage = service.can_manage(session)
    for member in service.org_members(session):
        row = st.columns([4, 2, 2, 1])
        row[0].markdown(
            f"**{html.escape(member.name or member.email)}**  \n"
            f"<span class='meta'>{html.escape(member.email)}</span>",
            unsafe_allow_html=True,
        )
        row[1].markdown(T.get("role_" + member.role, member.role))
        if manage and member.role != orgs.OWNER and member.user_id != session.user.id:
            promote = member.role == orgs.MEMBER
            if row[2].button(T["make_admin"] if promote else T["make_member"],
                             key=f"role_{member.user_id}", width="stretch"):
                try:
                    service.set_member_role(session, member.user_id,
                                            orgs.ADMIN if promote else orgs.MEMBER, lang)
                except service.OrgError as error:
                    st.error(error.message)
                else:
                    st.rerun()
            if row[3].button(T["remove_member"], key=f"rm_{member.user_id}", width="stretch"):
                try:
                    service.remove_member(session, member.user_id, lang)
                except service.OrgError as error:
                    st.error(error.message)
                else:
                    st.success(T["member_removed"])
                    st.rerun()

    if manage:
        with st.form("add_member_form", clear_on_submit=True):
            email = st.text_input(T["member_email"], key="add_member_email")
            if st.form_submit_button(T["add_btn"], type="primary"):
                try:
                    service.add_member(session, email, orgs.MEMBER, lang)
                except service.OrgError as error:
                    st.error(error.message)
                else:
                    st.success(T["member_added"])
                    st.rerun()
    else:
        st.caption(T["only_admins"])

    st.markdown("---")
    left, right = st.columns(2)
    with left:
        st.markdown(f"**{T['rename_company']}**")
        if manage:
            with st.form("rename_org_form"):
                new_name = st.text_input(T["company_name"], value=session.org_name or "", key="rename_org_input")
                if st.form_submit_button(T["rename_company"]):
                    try:
                        service.rename_org(session, new_name, lang)
                    except service.OrgError as error:
                        st.error(error.message)
                    else:
                        store_session(session)
                        st.success(T["company_renamed"])
                        st.rerun()
    with right:
        st.markdown(f"**{T['new_company']}**")
        with st.form("create_org_form", clear_on_submit=True):
            created_name = st.text_input(T["company_name"], key="create_org_input")
            if st.form_submit_button(T["create_company"]):
                try:
                    service.create_org(session, created_name, lang)
                except service.OrgError as error:
                    st.error(error.message)
                else:
                    store_session(session)
                    st.success(T["company_created"])
                    st.rerun()

    st.markdown("---")
    st.markdown(f"#### {T['branding']}")
    st.caption(T["branding_hint"])
    if manage:
        with st.form("branding_form"):
            b_name = st.text_input(T["brand_name"], value=session.brand_name or "", key="brand_name_input")
            b_accent = st.text_input(T["accent"], value=session.accent or "", key="brand_accent_input")
            b_logo = st.text_input(T["logo_url"], value=session.logo or "", key="brand_logo_input")
            if st.form_submit_button(T["save_branding"], type="primary"):
                try:
                    service.set_branding(session, b_name, b_accent, b_logo, lang)
                except service.OrgError as error:
                    st.error(error.message)
                else:
                    store_session(session)
                    st.success(T["branding_saved"])
                    st.rerun()
    else:
        st.caption(T["only_admins"])

    st.markdown("---")
    st.markdown(f"#### {T['companies']}")
    for org in service.my_orgs(session):
        row = st.columns([4, 2, 1])
        active = org.id == session.org_id
        row[0].markdown(f"**{html.escape(org.name)}**" + (" ✅" if active else ""))
        row[1].markdown(f"{org.members} {T['members_count']} · {T.get('role_' + org.role, org.role)}")
        if not active and row[2].button(T["enter_company"], key=f"switch_{org.id}", width="stretch"):
            try:
                service.switch_org(session, org.id, lang)
            except service.OrgError as error:
                st.error(error.message)
            else:
                store_session(session)
                st.rerun()


def projects_view(lang: str) -> None:
    T = T3[lang]
    session = current_session()
    top = st.columns([4, 1])
    with top[0]:
        st.markdown(
            f"<div style='font-size:26px;font-weight:700;color:#0F172A;margin-bottom:2px'>📁 {html.escape(T['projects'])}</div>"
            f"<div class='meta'>🏢 {html.escape(session.display_name or '')} · {html.escape(session.user.email)}</div>",
            unsafe_allow_html=True,
        )
    with top[1]:
        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        if st.button(T["back"], width="stretch", key="prj_back"):
            st.session_state.pop("view", None)
            st.rerun()

    st.markdown("<div style='height:10px'></div>", unsafe_allow_html=True)
    items = service.my_projects(session)
    if not items:
        st.markdown(f"<div class='block-card'>{html.escape(T['empty'])}</div>", unsafe_allow_html=True)
        st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
        if st.button(T["back"], key="prj_back_empty"):
            st.session_state.pop("view", None)
            st.rerun()
        return

    for project in items:
        rows = project.meta.get("rows", 0)
        score = project.meta.get("score", 0)
        when = friendly_date(project.created_at, lang)
        columns = st.columns([4, 1, 1])
        with columns[0]:
            st.markdown(
                f"<div class='block-card'><b>{html.escape(project.name)}</b>"
                f"<div class='meta'>{html.escape(project.filename)} · {rows:,} {html.escape(T['rows'])}"
                f" · {html.escape(T['score'])} {score} · {html.escape(when)}</div></div>",
                unsafe_allow_html=True,
            )
        with columns[1]:
            st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
            if st.button(T["open"], key=f"open_{project.id}", width="stretch"):
                try:
                    stored, raw = service.open_project(session, project.id, lang)
                except (service.AuthError, service.ProjectError) as error:
                    st.error(error.message)
                else:
                    st.session_state["pending"] = (raw, stored.filename, stored.sheet, stored.name)
                    st.session_state.pop("view", None)
                    st.rerun()
        with columns[2]:
            st.markdown("<div style='height:14px'></div>", unsafe_allow_html=True)
            if st.button(T["delete"], key=f"del_{project.id}", width="stretch"):
                service.delete_project(session, project.id)
                st.rerun()

        last = director.latest(project.id)
        if last and last.get("findings"):
            lines = "<br>".join(html.escape(line) for line in director.brief(last["findings"], lang).splitlines())
            st.markdown(f"<div class='meta'>🧭 {lines}</div>", unsafe_allow_html=True)
        else:
            st.markdown(f"<div class='meta'>🧭 {html.escape(T['director_none'])}</div>", unsafe_allow_html=True)
        if st.button(T["director_run"], key=f"dir_{project.id}"):
            try:
                stored, raw = service.open_project(session, project.id, lang)
            except (service.AuthError, service.ProjectError) as error:
                st.error(error.message)
            else:
                with st.spinner(T["director_title"]):
                    check_analysis = analyze(raw, stored.filename, stored.sheet, lang)
                    outcome = director.run(check_analysis, project.id, session.org_id or "", lang)
                if outcome["first_run"]:
                    st.info(T["director_first"])
                lines = "<br>".join(html.escape(line) for line in outcome["brief"].splitlines())
                st.markdown(f"<div class='meta'>🧭 {lines}</div>", unsafe_allow_html=True)
        st.markdown("<div style='height:6px'></div>", unsafe_allow_html=True)

    st.markdown(f"<div class='meta' style='margin-top:16px'>🔒 {html.escape(T['storage_note'])}</div>",
                unsafe_allow_html=True)
    st.markdown(f"<div class='meta'>🧭 {html.escape(T['director_note'])}</div>", unsafe_allow_html=True)


def main() -> None:
    if "lang" not in st.session_state:
        st.session_state["lang"] = "ar"
    cookie_ctl = _cookie_controller()
    sync_cookie(cookie_ctl, current_session(cookie_ctl))
    lang = sidebar(st.session_state["lang"])
    if lang != st.session_state["lang"]:
        st.session_state["lang"] = lang
        st.session_state.pop("analysis", None)
        st.session_state.pop("pdf", None)
        st.session_state.pop("xlsx", None)
        st.rerun()
    inject_css(lang == "ar")

    if st.session_state.get("view") == "projects":
        projects_view(lang)
        return

    if st.session_state.get("view") == "company":
        company_view(lang)
        return

    pending = st.session_state.get("pending")
    if pending and "analysis" not in st.session_state:
        raw, filename, sheet, source_label = pending
        try:
            with st.spinner(TEXTS[lang]["preparing"]):
                analysis = analyze(raw, filename, sheet, lang)
            st.session_state["analysis"] = analysis
            st.session_state["source_label"] = source_label
            st.session_state["source"] = {
                "raw": raw,
                "filename": filename,
                "sheet": sheet,
                "label": source_label,
            }
            st.session_state.pop("pending", None)
            st.session_state.pop("pdf", None)
            st.session_state.pop("xlsx", None)
            st.rerun()
        except ingest.ReadError as error:
            st.error(f"{TEXTS[lang]['error']}: {error}")
            st.session_state.pop("pending", None)
            empty_state(lang)
            return
        except Exception as error:  # a file we did not anticipate
            st.error(f"{TEXTS[lang]['error']}: {error}")
            st.session_state.pop("pending", None)
            empty_state(lang)
            return

    if "analysis" in st.session_state:
        analysis_view(st.session_state["analysis"], lang, st.session_state.get("source_label", ""))
    else:
        empty_state(lang)


main()
