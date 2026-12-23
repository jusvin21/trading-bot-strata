@echo off
REM Runs the paper-trading bot for today. Used by Windows Task Scheduler.
cd /d "%~dp0"
call venv\Scripts\activate.bat
if not exist data\live mkdir data\live
python step7_live.py >> data\live\run_log.txt 2>&1
REM Day 16: the momentum forward test (paper money). Never stops the main run.
python step16_forward.py --daily >> data\live\forward_log.txt 2>&1
REM Day 20: every report the app shows: the 500-stock screen, the 4 order sheets (a preview on most days;
REM acted on only after a month's last close) and the paper books report.
python step20_reports.py >> data\live\reports_log.txt 2>&1
REM Day 24: watchdog - a Windows notification if any step did not finish for today's close.
python -m bot.watchdog >> data\live\reports_log.txt 2>&1
