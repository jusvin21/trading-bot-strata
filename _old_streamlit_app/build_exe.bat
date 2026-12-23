@echo off
REM Builds TradingBot.exe (takes 3-8 minutes). Run from the trading-bot folder.
cd /d "%~dp0"
call venv\Scripts\activate.bat
pip install -q pyinstaller
pyinstaller --noconfirm --onefile --name TradingBot ^
  --collect-all streamlit --collect-all plotly --collect-all yfinance ^
  --copy-metadata streamlit --copy-metadata plotly --copy-metadata yfinance ^
  --add-data "dashboard.py;." --add-data "config.py;." --add-data "bot;bot" ^
  launcher.py
if exist dist\TradingBot.exe (
  copy /y dist\TradingBot.exe TradingBot.exe
  echo.
  echo Built TradingBot.exe in this folder. Double-click it to open the dashboard.
) else (
  echo Build failed. Use run_dashboard.bat instead, and send Claude the error above.
)
pause
