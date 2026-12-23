"""
STEP 1 - check that Python and the libraries are installed and the internet works.
Run:  python step1_check_setup.py
"""
import sys

print(f"Python version: {sys.version.split()[0]}")
if sys.version_info < (3, 10):
    print("Please install Python 3.10 or newer from python.org")
    sys.exit(1)

missing = []
for lib in ["pandas", "numpy", "yfinance", "requests"]:
    try:
        __import__(lib)
        print(f"  {lib}: installed")
    except ImportError:
        missing.append(lib)
        print(f"  {lib}: MISSING")
if missing:
    print("\nRun:  pip install -r requirements.txt")
    sys.exit(1)

from bot.data_layer import download

print("\nDownloading the last 5 days of RELIANCE from Yahoo Finance...")
df = download("RELIANCE", period="5d")
if df.empty:
    print("No data came back. Check your internet connection and try again.")
    sys.exit(1)
print(df.round(2))
print("\nSTEP 1 PASSED: setup works.")
