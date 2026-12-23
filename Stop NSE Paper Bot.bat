@echo off
REM Stops the NSE Paper Bot server (whatever is listening on port 8000 on this computer).
REM The daily bot run (run_daily.bat) is separate and is NOT affected.
set FOUND=0
for /f "tokens=5" %%p in ('netstat -ano ^| findstr "127.0.0.1:8000" ^| findstr LISTENING') do (
  taskkill /PID %%p /F >nul 2>&1
  set FOUND=1
)
if "%FOUND%"=="1" (echo NSE Paper Bot stopped.) else (echo NSE Paper Bot was not running.)
timeout /t 2 >nul
