"""Text, number and date helpers that survive real Egyptian business files.

Everything here is defensive: files exported from Excel in Arabic locales mix
Arabic-Indic digits, the Arabic thousands separator, currency words, and dates
written as dd/mm/yyyy strings or as Excel serial numbers. One function per job,
no global state.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd

ARABIC_DIGITS = "٠١٢٣٤٥٦٧٨٩"
PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_DIGIT_MAP = {ord(ch): str(i) for i, ch in enumerate(ARABIC_DIGITS)}
_DIGIT_MAP.update({ord(ch): str(i) for i, ch in enumerate(PERSIAN_DIGITS)})

CURRENCY_RE = re.compile(
    r"(ج\.?\s?م\.?|جنيه|EGP|LE\b|USD|US\$|\$|€|ريال|درهم|SAR|AED|KWD|QAR|دينار)",
    re.IGNORECASE,
)
NON_NUMERIC_RE = re.compile(r"[^0-9eE\.\-\+]")
# A cell only counts as a number if nothing is left after removing the pieces a
# human legitimately puts around one. "ORD-1144" must never become 1144.
NUMERIC_SHAPE_RE = re.compile(r"^[\s\d.,%\-+()]*$")
INVISIBLE_RE = re.compile(r"[\u200b-\u200f\u202a-\u202e\ufeff]")
WS_RE = re.compile(r"\s+")

# Column names that mean "this is a date" in Arabic and English files.
DATE_HINTS = (
    "تاريخ", "التاريخ", "يوم", "شهر", "سنه", "سنة", "date", "time", "month",
    "day", "created", "order_date", "invoice_date",
)

DATE_FORMATS = (
    "%Y-%m-%d",
    "%d/%m/%Y",
    "%Y/%m/%d",
    "%d-%m-%Y",
    "%m/%d/%Y",
    "%m-%d-%Y",
    "%d.%m.%Y",
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y %H:%M:%S",
    "%Y-%m",
    "%d %b %Y",
    "%b %Y",
    "%d %B %Y",
)


def fix_digits(text: str) -> str:
    """Turn ٠١٢ (and Persian ۰۱۲) into 0-9."""
    return text.translate(_DIGIT_MAP)


def strip_invisible(text: str) -> str:
    return INVISIBLE_RE.sub("", text)


def collapse_ws(text: str) -> str:
    return WS_RE.sub(" ", text).strip()


def clean_text(value):
    """Normalise one cell of text: digits, invisible marks, spacing."""
    if not isinstance(value, str):
        return value
    return collapse_ws(fix_digits(strip_invisible(value)))


def match_key(value) -> str:
    """Aggressive key used only for *matching* names, never for display.

    Arabic writers type the same product name with different alef forms, a
    trailing ta-marbuta or ha, and stray spaces. This folds those variants so
    "ساعة قطنى " and "ساعة قطن" compare equal.
    """
    if not isinstance(value, str):
        return str(value)
    text = clean_text(value).casefold()
    text = text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
    text = text.replace("ى", "ي").replace("ة", "ه")
    text = text.replace("ـ", "")
    text = re.sub(r"[^\w\u0600-\u06ff ]+", " ", text)
    return collapse_ws(text)


def to_number(value):
    """Parse a number out of messy business text. Returns np.nan when hopeless."""
    if value is None:
        return np.nan
    if isinstance(value, bool):
        return np.nan
    if isinstance(value, (int, float, np.integer, np.floating)):
        try:
            if np.isnan(value):
                return np.nan
        except (TypeError, ValueError):
            pass
        return float(value)
    text = fix_digits(strip_invisible(str(value))).strip()
    if not text or text.lower() in {"nan", "none", "null", "-", "—", "n/a"}:
        return np.nan
    negative = text.startswith("(") and text.endswith(")")
    if negative:
        text = text[1:-1]
    text = CURRENCY_RE.sub("", text)
    text = text.replace(",", "").replace("٬", "").replace(" ", "")
    text = text.rstrip("%").strip()
    text = NON_NUMERIC_RE.sub("", text)
    if text in {"", "-", "+", ".", "e"}:
        return np.nan
    try:
        number = float(text)
    except ValueError:
        return np.nan
    return -number if negative else number


def _parse_one(value):
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    if isinstance(value, (datetime, date)):
        return datetime(value.year, value.month, value.day)
    if isinstance(value, (int, float, np.integer, np.floating)):
        try:
            if np.isnan(value):
                return None
        except (TypeError, ValueError):
            return None
        serial = float(value)
        # Excel serial dates sit roughly between 1982 and 2064.
        if 3000 <= serial <= 80000:
            return datetime(1899, 12, 30) + timedelta(days=serial)
        return None
    text = fix_digits(strip_invisible(str(value))).strip()
    if not text or text.lower() in {"nan", "none", "null", "-", "—"}:
        return None
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    try:
        return pd.to_datetime(text, dayfirst=True, errors="raise").to_pydatetime()
    except (ValueError, TypeError, OverflowError):
        return None


def date_coverage(series: pd.Series) -> float:
    """Share of non-empty cells that parse as a date. Cheap sample-based check."""
    sample = series.dropna()
    if sample.empty:
        return 0.0
    if len(sample) > 300:
        sample = sample.head(300)
    parsed = sum(1 for value in sample if _parse_one(value) is not None)
    return parsed / len(sample)


def to_datetimes(series: pd.Series) -> pd.Series:
    """Vectorised parse first (fast path), elementwise fallback for the rest."""
    as_text = series.map(lambda v: fix_digits(str(v)) if not isinstance(v, (datetime, date, pd.Timestamp)) else v)
    result = pd.Series(pd.NaT, index=series.index, dtype="datetime64[ns]")
    for fmt in DATE_FORMATS:
        missing = result.isna()
        if not missing.any():
            break
        attempt = pd.to_datetime(as_text[missing], format=fmt, errors="coerce")
        result.loc[missing] = attempt
    missing = result.isna()
    if missing.any():
        rest = series[missing].map(_parse_one)
        result.loc[missing] = pd.to_datetime(rest, errors="coerce")
    return result


def is_numeric_like(value) -> bool:
    """True only when the whole cell is a number (digits, separators, currency)."""
    if value is None:
        return False
    if isinstance(value, (int, float, np.integer, np.floating)) and not isinstance(value, bool):
        return True
    text = CURRENCY_RE.sub("", fix_digits(strip_invisible(str(value)))).strip()
    if not text:
        return False
    return NUMERIC_SHAPE_RE.match(text) is not None


def numeric_like_ratio(series: pd.Series) -> float:
    sample = series.dropna()
    if sample.empty:
        return 0.0
    if len(sample) > 500:
        sample = sample.head(500)
    return sum(1 for value in sample if is_numeric_like(value)) / len(sample)


def numeric_coverage(series: pd.Series) -> float:
    sample = series.dropna()
    if sample.empty:
        return 0.0
    if len(sample) > 300:
        sample = sample.head(300)
    parsed = sum(1 for value in sample if not np.isnan(to_number(value)))
    return parsed / len(sample)


def looks_like_date_column(name: str) -> bool:
    lowered = str(name).casefold()
    return any(hint in lowered for hint in DATE_HINTS)


def human_number(value, lang: str = "ar", digits: int = 0) -> str:
    """1,234,567 style formatting that never shows scientific notation."""
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)
    if digits == 0 and abs(number) < 1000 and number != int(number):
        digits = 2
    text = f"{number:,.{digits}f}"
    return text


def human_pct(value, digits: int = 1) -> str:
    if value is None or (isinstance(value, float) and np.isnan(value)):
        return "—"
    return f"{value:,.{digits}f}%"


def human_money(value, lang: str = "ar", digits: int = 0) -> str:
    text = human_number(value, lang, digits)
    if text == "—":
        return text
    return f"{text} ج.م" if lang == "ar" else f"EGP {text}"
