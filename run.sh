#!/usr/bin/env bash
# تشغيل البرنامج على ماك أو لينكس
set -e
cd "$(dirname "$0")"
if [ ! -d ".venv" ]; then
  echo "أول مرة: بجهّز البيئة..."
  python3 -m venv .venv
  ./.venv/bin/pip install --upgrade pip >/dev/null
  ./.venv/bin/pip install -r requirements.txt
fi
./.venv/bin/streamlit run app.py
