@echo off
REM Double-click this file to open the trading bot dashboard in your browser.
cd /d "%~dp0"
if not exist venv\Scripts\activate.bat (
  echo First-time setup: creating the Python environment...
  python -m venv venv
  call venv\Scripts\activate.bat
  pip install -r requirements.txt
) else (
  call venv\Scripts\activate.bat
)
pip install -q -r requirements.txt
streamlit run dashboard.py
pause
