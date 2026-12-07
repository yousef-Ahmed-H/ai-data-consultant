"""Reading files without asking the user any questions.

CSV files from Egyptian Windows machines are usually cp1256, sometimes UTF-8
with a BOM, sometimes semicolon separated. Excel files can carry several
sheets. JSON exports happen too. Everything is tried and the best read wins.
"""

from __future__ import annotations

import io
import json

import pandas as pd

ENCODINGS = ("utf-8-sig", "utf-8", "cp1256", "cp1252", "latin-1")
DELIMITERS = (",", ";", "\t", "|")

# Ceiling for an uploaded file, measured against the free hosting tier.
#
# The container gets about 1 GB of memory and Streamlit itself takes a few
# hundred MB of it. Measured peak memory while reading a file with this code
# (Python + pandas + openpyxl), on top of a 99 MB baseline:
#
#   9.5 MB Excel, 200k rows  -> +313 MB  (parse alone took 27 s)
#   18.8 MB CSV, 200k rows   -> +310 MB
#
# Excel costs about 33 MB of memory per MB of file, so a 25 MB Excel is
# roughly 800 MB on its own and takes the container down mid-parse. 10 MB is
# the largest file that still leaves room for the app, so that is the cap for
# every type. The 500k-row guard further down cannot protect against this: it
# runs after the parse, and the parse is what runs out of memory.
MAX_UPLOAD_MB = 10
MAX_UPLOAD_BYTES = MAX_UPLOAD_MB * 1024 * 1024

EXCEL_EXTENSIONS = (".xlsx", ".xlsm", ".xls")
CSV_EXTENSIONS = (".csv", ".txt", ".tsv")
JSON_EXTENSIONS = (".json",)


class ReadError(Exception):
    """A file we could not turn into a table, with a reason a human can read."""


def file_kind(filename: str) -> str:
    lowered = filename.lower()
    if lowered.endswith(EXCEL_EXTENSIONS):
        return "excel"
    if lowered.endswith(JSON_EXTENSIONS):
        return "json"
    if lowered.endswith(CSV_EXTENSIONS):
        return "csv"
    return "unknown"


def _decode(raw: bytes) -> tuple[str, str]:
    """Return (text, encoding). cp1256 decodes anything, so score the results."""
    best_text, best_encoding, best_score = "", "utf-8", -1.0
    for encoding in ENCODINGS:
        try:
            text = raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
        sample = text[:4000]
        bad = sample.count("\ufffd")
        arabic = sum(1 for ch in sample if "\u0600" <= ch <= "\u06ff")
        mojibake = sum(sample.count(marker) for marker in ("Ã", "Ø", "Ù", "Â"))
        score = arabic * 1.0 - bad * 50 - mojibake * 3
        if score > best_score:
            best_text, best_encoding, best_score = text, encoding, score
    if not best_text:
        raise ReadError("الملف مش نص مقروء، جرّب ترفعه Excel أو CSV.")
    return best_text, best_encoding


def _sniff_delimiter(text: str) -> str:
    head = "\n".join(text.splitlines()[:30])
    best, best_count = ",", 0
    for delimiter in DELIMITERS:
        count = head.count(delimiter)
        if count > best_count:
            best, best_count = delimiter, count
    return best


def list_sheets(raw: bytes, filename: str) -> list[str]:
    """Sheet names for Excel files; a single pseudo-sheet for everything else."""
    if file_kind(filename) != "excel":
        return []
    try:
        with pd.ExcelFile(io.BytesIO(raw)) as book:
            return list(book.sheet_names)
    except Exception:
        return []


def read_table(raw: bytes, filename: str, sheet: str | None = None) -> tuple[pd.DataFrame, dict]:
    """Read a file into a DataFrame plus a small note about how it was read."""
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ReadError(
            f"الملف أكبر من {MAX_UPLOAD_MB} ميجا. النسخة دي بتحلل لحد {MAX_UPLOAD_MB} ميجا في الملف الواحد — قسّمه على أكتر من ملف وارفعهم واحد ورا التاني."
        )
    kind = file_kind(filename)
    meta: dict = {"kind": kind, "encoding": None, "delimiter": None, "sheet": sheet}

    if kind == "excel":
        try:
            book = pd.ExcelFile(io.BytesIO(raw))
        except Exception as exc:  # corrupt file, password, wrong extension
            raise ReadError(f"مش قادر أفتح ملف الإكسل: {exc}") from exc
        chosen = sheet if sheet in book.sheet_names else book.sheet_names[0]
        frame = book.parse(chosen)
        meta["sheet"] = chosen
        meta["sheets"] = list(book.sheet_names)
    elif kind == "json":
        text, encoding = _decode(raw)
        meta["encoding"] = encoding
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise ReadError(f"ملف JSON فيه خطأ في الصيغة: {exc}") from exc
        frame = _frame_from_json(payload)
    elif kind in {"csv", "unknown"}:
        text, encoding = _decode(raw)
        delimiter = _sniff_delimiter(text)
        meta["encoding"] = encoding
        meta["delimiter"] = delimiter
        try:
            frame = pd.read_csv(
                io.StringIO(text),
                sep=delimiter,
                engine="python",
                on_bad_lines="skip",
                skip_blank_lines=True,
            )
        except Exception as exc:
            raise ReadError(f"مش قادر أقرأ الملف كجدول: {exc}") from exc
    else:
        raise ReadError("نوع الملف مش مدعوم في النسخة الأولى (CSV / Excel / JSON).")

    if frame is None or frame.empty:
        raise ReadError("الملف فاضي أو مفيش فيه صفوف بيانات.")

    frame.columns = [str(column) for column in frame.columns]
    return frame, meta


def _frame_from_json(payload) -> pd.DataFrame:
    if isinstance(payload, list):
        return pd.DataFrame(payload)
    if isinstance(payload, dict):
        for key in ("data", "rows", "records", "items", "results"):
            value = payload.get(key)
            if isinstance(value, list) and value:
                return pd.DataFrame(value)
        # A dict of columns, or a dict of dicts keyed by id.
        try:
            return pd.DataFrame(payload)
        except Exception as exc:
            raise ReadError(f"شكل الـJSON مش جدول: {exc}") from exc
    raise ReadError("شكل الـJSON مش جدول.")
