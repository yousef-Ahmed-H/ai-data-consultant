@echo off
chcp 65001 >nul
REM تشغيل البرنامج على ويندوز - دوس عليه دبل كليك
cd /d "%~dp0"
if not exist ".venv" (
  echo اول مرة: بجهز البيئة...
  python -m venv .venv
  call .venv\Scripts\activate.bat
  python -m pip install --upgrade pip
  pip install -r requirements.txt
) else (
  call .venv\Scripts\activate.bat
)
streamlit run app.py
pause
