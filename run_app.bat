@echo off
REM Double-click this file to open the React + FastAPI app at http://localhost:8000
REM The old Streamlit dashboard was retired on 7 Dec 2026 (kept in _old_streamlit_app, not used).
cd /d "%~dp0"
if not exist venv\Scripts\activate.bat (
  echo First-time setup: creating the Python environment...
  python -m venv venv
)
call venv\Scripts\activate.bat
python -c "import fastapi, uvicorn" 2>nul || pip install -q -r requirements.txt
echo.
echo  NSE Paper Bot is starting. Your browser will open in a few seconds.
echo  API docs: http://localhost:8000/docs     Close this window to stop the app.
echo.
start "" /b cmd /c "timeout /t 3 >nul & start http://localhost:8000"
python -m uvicorn api.main:app --host 127.0.0.1 --port 8000
pause
