@echo off
REM Registers two Windows tasks, Monday to Friday:
REM   TradingBotDaily  7:00 PM  prices, paper books, and every report (screen, order sheets, daily insights + news, letter)
REM   TradingBotNews   9:00 AM  the night's NSE filings and headlines, before the open
REM Your laptop must be on and you must be logged in at those times.
cd /d "%~dp0"
schtasks /create /tn "TradingBotDaily" /tr "\"%~dp0run_daily.bat\"" /sc weekly /d MON,TUE,WED,THU,FRI /st 19:00 /f
set A=%errorlevel%
schtasks /create /tn "TradingBotNews" /tr "\"%~dp0news_morning.bat\"" /sc weekly /d MON,TUE,WED,THU,FRI /st 09:00 /f
set B=%errorlevel%
echo.
if %A%==0 (echo Scheduled: TradingBotDaily, every weekday at 7:00 PM.) else (echo Could not create TradingBotDaily.)
if %B%==0 (echo Scheduled: TradingBotNews, every weekday at 9:00 AM.) else (echo Could not create TradingBotNews.)
if not %A%==0 echo Try right-clicking this file and choosing "Run as administrator".
echo.
schtasks /query /tn "TradingBotDaily" /fo LIST | findstr /i "TaskName Next Status"
schtasks /query /tn "TradingBotNews" /fo LIST | findstr /i "TaskName Next Status"
echo.
echo To remove them later:  schtasks /delete /tn "TradingBotDaily" /f   and   schtasks /delete /tn "TradingBotNews" /f
pause
