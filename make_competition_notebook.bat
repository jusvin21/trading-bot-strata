@echo off
REM Builds and runs the competition notebooks, then opens the honest (point-in-time) one in Jupyter.
REM   competition.ipynb      : today's 50 Nifty stocks (survivorship bias: too kind)
REM   competition_pit.ipynb  : every NSE share, top 500 by money traded each month, incl. later-delisted ones
REM For the organisers' data:  python make_notebook.py --data "C:\path\to\their\data" --run
cd /d "%~dp0"
python make_notebook.py --run
if exist data\pit\panel.pkl python make_notebook.py --data data/pit/panel.pkl --universe-top 500 --out competition_pit.ipynb --run
python -m notebook competition_pit.ipynb
