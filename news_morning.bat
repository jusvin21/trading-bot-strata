@echo off
REM Reads the night's NSE filings and business headlines before the open (9:00 AM task).
REM Headlines and links only. Never places an order.
cd /d "%~dp0"
call venv\Scripts\activate.bat
if not exist data\live mkdir data\live
python step23_news.py >> data\live\news_log.txt 2>&1
