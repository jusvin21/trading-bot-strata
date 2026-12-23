@echo off
REM Builds, runs and opens the Beat the Market notebook (version 2: momentum with brakes).
REM   Drag the organisers' file or folder onto this file, or:  make_competition_notebook.bat "C:\path\to\their\data"
REM   .csv, .xlsx, .zip or a folder of them; kit\data.py lists the layouts it understands.
REM   Without a file it opens the finished demo on old NSE prices.
set "PRICES=%~f1"
cd /d "%~dp0"
if exist venv\Scripts\activate.bat call venv\Scripts\activate.bat
python -c "import nbformat, nbclient, ipykernel, notebook, openpyxl" 2>nul || pip install -q -r requirements.txt
if "%~1"=="" (
  python -m notebook beat_the_market_demo_india.ipynb
  goto :eof
)
python make_notebook_v2.py --data "%PRICES%" --out beat_the_market.ipynb --run
if errorlevel 1 (
  echo.
  echo The notebook stopped with an error. Read the last lines above.
  pause
  goto :eof
)
python -m notebook beat_the_market.ipynb
