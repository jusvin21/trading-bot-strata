"""
step21_dryrun.py - month-end dry run: does the order sheet name exactly what the paper books traded?

Run on the laptop any evening after run_daily.bat (needs data/forward/state.json and the NSE files):

    venv\\Scripts\\python step21_dryrun.py

Writes data/reports/dryrun_<last day>.md and prints the verdict. Reads only; changes no paper book.
Paper trading only. Not investment advice. Nothing is sent to a broker.
"""
from __future__ import annotations

from bot import dryrun, forward, lowvol, screen500


def main() -> None:
    st = forward.load()
    if not st or not st.get("rebalances"):
        print("No paper rebalances yet; nothing to check.")
        return
    pn = lowvol.make_panel("pit", exam=True)
    res = dryrun.compare(pn, st)
    md = dryrun.to_markdown(res)
    out = screen500.REPORTS_DIR / f"dryrun_{st.get('last_day', 'latest')}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(md, encoding="utf-8")
    print(md)
    print(f"\nSaved {out}")


if __name__ == "__main__":
    main()
