"""
dashboard.py - the bot's screen. Start it by double-clicking run_dashboard.bat,
or from Command Prompt:  streamlit run dashboard.py

CODING IDEAS: Streamlit turns a Python script into a web page. Every time you
touch a widget, the whole script reruns top to bottom with the new values.
Plotly draws interactive charts (zoom, hover). @st.cache_data stops us from
re-reading the same CSV on every rerun.
"""
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

import config
from bot.costs import charges
from bot.data_layer import check, load
from bot.demo import run_demo
from bot.metrics import drawdown, report

st.set_page_config(page_title="NSE Paper Trading Bot", layout="wide")


# ------------------------------------------------------------------ helpers
def saved_symbols() -> list[str]:
    if not config.DAILY_DIR.exists():
        return []
    names = sorted(p.stem for p in config.DAILY_DIR.glob("*.csv"))
    return [n.replace("IDX_", "^").replace("and", "&") for n in names]


@st.cache_data
def get_prices(symbol: str) -> pd.DataFrame:
    return load(symbol)


def price_chart(df, symbol, trades=None, smas=(20, 50)):
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.75, 0.25],
                        vertical_spacing=0.03)
    fig.add_trace(go.Candlestick(x=df.index, open=df["Open"], high=df["High"], low=df["Low"],
                                 close=df["Close"], name=symbol), row=1, col=1)
    for n in smas:
        if len(df) > n:
            fig.add_trace(go.Scatter(x=df.index, y=df["Close"].rolling(n).mean(),
                                     name=f"SMA {n}", line=dict(width=1.3)), row=1, col=1)
    if trades is not None and not trades.empty:
        for side, color, sym in (("BUY", "#16a34a", "triangle-up"), ("SELL", "#dc2626", "triangle-down")):
            t = trades[trades["side"] == side]
            fig.add_trace(go.Scatter(x=t["time"], y=t["price"], mode="markers", name=side,
                                     marker=dict(color=color, size=14, symbol=sym),
                                     text=t["reason"], hovertemplate="%{text}<br>Rs %{y:,.2f}"),
                          row=1, col=1)
    fig.add_trace(go.Bar(x=df.index, y=df["Volume"], name="Volume",
                         marker_color="rgba(100,116,139,0.5)"), row=2, col=1)
    fig.update_layout(height=600, xaxis_rangeslider_visible=False, margin=dict(t=30, b=10),
                      legend=dict(orientation="h", y=1.04))
    fig.update_xaxes(rangebreaks=[dict(bounds=["sat", "mon"])])   # hide weekends
    return fig


# ------------------------------------------------------------------ layout
st.sidebar.title("NSE Paper Trading Bot")
st.sidebar.caption("Simulated money, real NSE prices, real costs.")
page = st.sidebar.radio("Page", ["Live account", "Analysts today", "Bot comparison", "Market data",
                                 "Demo trade", "Backtest", "Walk-forward", "Cost calculator"])

symbols = saved_symbols()
if not symbols and page != "Cost calculator":
    st.error("No saved prices yet. Run `python step2_get_data.py` first, then refresh this page.")
    st.stop()

# ------------------------------------------------------------------ live account
if page == "Live account":
    import json

    st.header("Live paper account")
    state_file = config.LIVE_DIR / "state.json"
    if not state_file.exists():
        st.info("No live account yet. After 3:45 PM on a trading day run `python step7_live.py` "
                "(or double-click run_daily.bat). Then refresh this page.")
        st.stop()
    state = json.loads(state_file.read_text())
    bk = state["broker"]
    eq_path, j_path, t_path = (config.LIVE_DIR / f for f in ("equity.csv", "journal.csv", "trades.csv"))
    eq = pd.read_csv(eq_path, parse_dates=["time"]) if eq_path.exists() else pd.DataFrame()
    last_eq = eq["equity"].iloc[-1] if len(eq) else bk["cash"]
    m = st.columns(4)
    m[0].metric("Equity", f"Rs {last_eq:,.0f}", f"{(last_eq / bk['starting_capital'] - 1):+.2%} since start")
    m[1].metric("Cash", f"Rs {bk['cash']:,.0f}")
    m[2].metric("Open positions", len(bk["positions"]))
    m[3].metric("Last trading day processed", state["last_day"])
    st.caption(f"Strategy: {state.get('strategy', '-')}. Saved {state.get('saved_at', '-')}.")

    if len(eq) > 1:
        bm = load(config.BENCHMARK)["Close"]
        bm = bm[bm.index >= eq["time"].iloc[0]]
        fig = go.Figure(go.Scatter(x=eq["time"], y=eq["equity"], name="Bot", line=dict(width=2)))
        if len(bm):
            fig.add_trace(go.Scatter(x=bm.index, y=bm / bm.iloc[0] * bk["starting_capital"],
                                     name="Nifty 50", line=dict(dash="dot")))
        fig.update_layout(title="Account value vs Nifty 50", height=320, margin=dict(t=40, b=10))
        st.plotly_chart(fig, width="stretch")

    c1, c2 = st.columns(2)
    c1.subheader("Holdings")
    if bk["positions"]:
        c1.dataframe(pd.DataFrame([{"Stock": s_, "Qty": p["qty"], "Avg price": round(p["avg_price"], 2),
                                    "Since": p["entry_time"]} for s_, p in bk["positions"].items()]),
                     hide_index=True, width="stretch")
    else:
        c1.write("None yet.")
    c2.subheader("Orders for the next open")
    if bk["open_orders"]:
        c2.dataframe(pd.DataFrame(bk["open_orders"])[["symbol", "side", "qty", "kind", "price", "reason"]],
                     hide_index=True, width="stretch")
    else:
        c2.write("None.")

    reports = sorted((config.LIVE_DIR / "reports").glob("*.md"), reverse=True)
    if reports:
        st.subheader("Daily report: why the bot did what it did")
        pick = st.selectbox("Day", [r.stem for r in reports])
        st.markdown((config.LIVE_DIR / "reports" / f"{pick}.md").read_text(encoding="utf-8"))
    if j_path.exists():
        with st.expander("Full trade journal"):
            st.dataframe(pd.read_csv(j_path), hide_index=True, width="stretch")
    if t_path.exists():
        with st.expander("Closed trades"):
            st.dataframe(pd.read_csv(t_path), hide_index=True, width="stretch")

# ------------------------------------------------------------------ analysts
elif page == "Analysts today":
    from bot.live import analyst_table

    st.header("Analyst panel: every stock, latest day")
    st.caption("Each analyst scores a stock from -1 (against) to +1 (for) and says why. "
               "Signal 1 = the bot would hold it. Panel score ranks the candidates. "
               "Fundamentals are shown for information; they are never used in backtests "
               "(only today's values exist, so testing with them would be lookahead bias).")

    @st.cache_data(show_spinner="Asking the analysts...")
    def table():
        return analyst_table()

    t = table()
    score_cols = [c for c in t.columns if c not in ("Stock", "Date") and not c.endswith("reason")]
    st.dataframe(t[["Stock", "Date"] + score_cols], hide_index=True, width="stretch", height=380)
    pick = st.selectbox("Explain one stock", t["Stock"].tolist())
    row = t[t["Stock"] == pick].iloc[0]
    st.markdown(f"**{pick}** on {row['Date']}: signal **{row['Signal']}**, panel score "
                f"**{row['Panel score']:+.2f}**")
    for c in [c for c in t.columns if c.endswith(" reason")]:
        name = c[:-7]
        st.markdown(f"- **{name}** ({row[name]:+.2f}): {row[c]}")

# ------------------------------------------------------------------ comparison
elif page == "Bot comparison":
    st.header("How each idea did on unseen data")
    st.caption("Every row is a full walk-forward test, Dec 2023 to Nov 2025. A change is kept only "
               "if it raised the out-of-sample Sharpe ratio. Run `python step6_compare.py` to refresh.")
    p = config.DATA_DIR / "strategy_comparison.csv"
    if not p.exists():
        st.info("Run `python step6_compare.py` first (about 10 minutes).")
        st.stop()
    cmp_ = pd.read_csv(p)
    fig = go.Figure(go.Bar(x=cmp_["Sharpe"], y=cmp_["Change"], orientation="h",
                           marker_color=["#16a34a" if k == "yes" else "#94a3b8" if k == "no" else "#2563eb"
                                         for k in cmp_["Kept"]],
                           text=cmp_["Sharpe"], textposition="outside"))
    fig.update_layout(title="Out-of-sample Sharpe (green = kept, grey = dropped, blue = Nifty)",
                      height=420, margin=dict(t=40, b=10, l=10), yaxis=dict(autorange="reversed"))
    st.plotly_chart(fig, width="stretch")
    st.dataframe(cmp_, hide_index=True, width="stretch")

# ------------------------------------------------------------------ page 1
elif page == "Market data":
    st.header("Market data")
    c1, c2 = st.columns([2, 1])
    symbol = c1.selectbox("Stock", symbols, index=symbols.index("RELIANCE") if "RELIANCE" in symbols else 0)
    span = c2.radio("Period", ["1M", "6M", "1Y", "5Y"], index=2, horizontal=True)
    df = get_prices(symbol)
    days = {"1M": 22, "6M": 126, "1Y": 252, "5Y": len(df)}[span]
    view = df.tail(days)

    last, prev = df["Close"].iloc[-1], df["Close"].iloc[-2]
    yr = df["Close"].iloc[-1] / df["Close"].iloc[-min(252, len(df))] - 1
    vol = df["Close"].pct_change().tail(252).std() * (252 ** 0.5)
    m = st.columns(4)
    m[0].metric("Last close", f"Rs {last:,.2f}", f"{(last / prev - 1):+.2%}")
    m[1].metric("1-year return", f"{yr:+.1%}")
    m[2].metric("Yearly volatility", f"{vol:.1%}", help="Typical size of yearly swings. Higher = riskier.")
    m[3].metric("Candles saved", f"{len(df):,}", f"since {df.index[0].date()}")

    st.plotly_chart(price_chart(view, symbol), width="stretch")

    warns = check(symbol, df)
    with st.expander(f"Data quality: {len(warns)} warning(s)", expanded=bool(warns)):
        if warns:
            for w in warns:
                st.warning(w)
            st.caption("A big one-day move may be real news or a data error. Check NSE corporate actions.")
        else:
            st.success("No problems found.")

# ------------------------------------------------------------------ page 2
elif page == "Demo trade":
    st.header("Demo trade")
    st.caption("Buys at the open of the first day, places a stop-loss, and sells after the holding "
               "period if the stop isn't hit. Every rupee of cost is charged.")
    c = st.columns(4)
    symbol = c[0].selectbox("Stock", [s for s in symbols if not s.startswith("^")])
    invest = c[1].number_input("Invest (Rs)", 5_000, 100_000, 50_000, step=5_000)
    stop_pct = c[2].slider("Stop-loss %", 1.0, 20.0, 5.0, 0.5)
    hold = c[3].slider("Holding days", 5, 250, 60)

    df = get_prices(symbol)
    if len(df) < hold + 1:
        st.error("Not enough saved data for that holding period.")
        st.stop()
    broker, window = run_demo(df, symbol, invest, stop_pct, hold)
    j = broker.journal_df()
    s = broker.summary({symbol: window["Close"].iloc[-1]})

    m = st.columns(4)
    m[0].metric("Final equity", f"Rs {s['equity']:,.0f}", f"{s['return_pct']:+.2f}%")
    m[1].metric("Profit / loss", f"Rs {s['realised_pnl']:,.0f}")
    m[2].metric("Charges paid", f"Rs {s['total_charges']:,.2f}")
    exit_reason = j[j["side"] == "SELL"]["reason"].iloc[-1] if (j["side"] == "SELL").any() else "-"
    m[3].metric("Exit", exit_reason)

    st.plotly_chart(price_chart(window, symbol, trades=j[j["status"] == "FILLED"]),
                    width="stretch")

    eq = pd.DataFrame(broker.equity_curve)
    fig = go.Figure(go.Scatter(x=eq["time"], y=eq["equity"], fill="tozeroy", name="Equity"))
    fig.add_hline(y=broker.starting_capital, line_dash="dot", annotation_text="Starting capital")
    fig.update_layout(title="Account value (equity curve)", height=300, margin=dict(t=40, b=10),
                      yaxis=dict(range=[eq["equity"].min() * 0.98, eq["equity"].max() * 1.02]))
    st.plotly_chart(fig, width="stretch")

    st.subheader("Trade journal")
    st.dataframe(j[["time", "side", "kind", "qty", "price", "value", "charges", "pnl", "reason"]],
                 width="stretch", hide_index=True)

# ------------------------------------------------------------------ page 3
elif page == "Backtest":
    from bot.backtest import load_benchmark, load_universe, run_backtest
    from bot.strategies import SMATrend

    st.header("Backtest")
    st.caption(f"All saved stocks except {', '.join(config.EXCLUDE)}, from Jun 2022 to the holdout "
               f"date ({config.HOLDOUT_START}). Up to {config.MAX_POSITIONS} stocks at once, equal money "
               "each. In-sample: these results flatter the strategy. See Walk-forward for the honest test.")
    kind = st.radio("Strategy", ["Final bot (live settings)", "Day 3 baseline (SMA trend)"],
                    horizontal=True)
    c = st.columns(2)
    fast = c[0].select_slider("Fast moving average (days)", [10, 20, 30, 50],
                              config.LIVE_STRATEGY["fast"])
    slow = c[1].select_slider("Slow moving average (days)", [50, 100, 150, 200],
                              config.LIVE_STRATEGY["slow"])
    if fast >= slow:
        st.error("Fast must be shorter than slow.")
        st.stop()

    @st.cache_data(show_spinner="Running backtest...")
    def bt(fast, slow, kind):
        from bot.indicators import breadth
        from bot.risk import RiskManager
        from bot.strategies import AnalystPanel
        data, bm = load_universe(), load_benchmark()
        if kind.startswith("Final"):
            opts = {k: v for k, v in config.LIVE_STRATEGY.items() if k not in ("fast", "slow")}
            strat = AnalystPanel(fast, slow, bench=bm,
                                 breadth=breadth({s_: d["Close"] for s_, d in data.items()}), **opts)
            r = run_backtest(strat, data, start="2022-06-01", risk=RiskManager(**config.LIVE_RISK))
        else:
            r = run_backtest(SMATrend(fast, slow), data, start="2022-06-01")
        return r.equity, r.round_trips, report(r, bm), bm

    eq, trips, rep, bm = bt(fast, slow, kind)
    bmc = bm[(bm.index >= eq.index[0]) & (bm.index <= eq.index[-1])]
    bm_eq = bmc / bmc.iloc[0] * eq.iloc[0]

    m = st.columns(5)
    s_ = rep["Strategy"]
    m[0].metric("Total return", f"{s_['Total return %']:.1f}%",
                f"{s_['Total return %'] - rep['Nifty 50 buy & hold']['Total return %']:+.1f} pts vs Nifty")
    m[1].metric("Sharpe", f"{s_['Sharpe']:.2f}", f"Nifty {rep['Nifty 50 buy & hold']['Sharpe']:.2f}",
                delta_color="off")
    m[2].metric("Max drawdown", f"{s_['Max drawdown %']:.1f}%")
    m[3].metric("Win rate", f"{s_['Win rate %']:.0f}%")
    m[4].metric("Expectancy", f"{s_['Expectancy %/trade']:.2f}% / trade")

    fig = go.Figure()
    fig.add_trace(go.Scatter(x=eq.index, y=eq, name="Strategy", line=dict(width=2)))
    fig.add_trace(go.Scatter(x=bm_eq.index, y=bm_eq, name="Nifty 50 buy & hold",
                             line=dict(width=1.5, dash="dot")))
    fig.update_layout(title="Account value vs Nifty 50 (both start at Rs 1,00,000)", height=380,
                      margin=dict(t=40, b=10), legend=dict(orientation="h", y=1.1))
    st.plotly_chart(fig, width="stretch")

    dd = drawdown(eq) * 100
    fig = go.Figure(go.Scatter(x=dd.index, y=dd, fill="tozeroy", name="Drawdown",
                               line=dict(color="#dc2626")))
    fig.update_layout(title="Drawdown: % below the previous peak", height=220, margin=dict(t=40, b=10),
                      yaxis_ticksuffix="%")
    st.plotly_chart(fig, width="stretch")

    c1, c2 = st.columns([1, 2])
    c1.subheader("Report card")
    c1.dataframe(rep, width="stretch")
    c2.subheader("Closed trades")
    c2.dataframe(trips.sort_values("exit_time", ascending=False), width="stretch", hide_index=True,
                 height=420)

elif page == "Walk-forward":
    from bot.walkforward import walk_forward
    from bot.backtest import load_benchmark

    st.header("Walk-forward: the honest test")
    st.caption("Tune on 18 months, test on the next 6 months that the tuning never saw, slide forward, "
               "repeat. Only test periods count. The holdout (from "
               f"{config.HOLDOUT_START}) stays locked and is not used here.")

    @st.cache_data(show_spinner="Running walk-forward (about a minute)...")
    def wf():
        return walk_forward(progress=lambda *_: None)

    if st.button("Run walk-forward", type="primary") or "wf_done" in st.session_state:
        st.session_state["wf_done"] = True
        res = wf()
        m = st.columns(3)
        m[0].metric("Avg Sharpe when tuning", f"{res['avg_train_sharpe']:.2f}")
        m[1].metric("Avg Sharpe on unseen data", f"{res['avg_test_sharpe']:.2f}",
                    f"{res['avg_test_sharpe'] - res['avg_train_sharpe']:+.2f}")
        oos = res["summary"]
        m[2].metric("Out-of-sample return", f"{oos.iloc[0, 0]:.1f}%",
                    f"{oos.iloc[0, 0] - oos.iloc[0, 1]:+.1f} pts vs Nifty")

        eq = res["oos_equity"]
        bm = load_benchmark()
        bm = bm[(bm.index >= eq.index[0]) & (bm.index <= eq.index[-1])]
        fig = go.Figure()
        fig.add_trace(go.Scatter(x=eq.index, y=eq, name="Strategy (out-of-sample)", line=dict(width=2)))
        fig.add_trace(go.Scatter(x=bm.index, y=bm / bm.iloc[0] * eq.iloc[0], name="Nifty 50",
                                 line=dict(width=1.5, dash="dot")))
        fig.update_layout(title="Stitched test periods vs Nifty 50", height=360, margin=dict(t=40, b=10),
                          legend=dict(orientation="h", y=1.1))
        st.plotly_chart(fig, width="stretch")

        w = res["windows"]
        fig = go.Figure([go.Bar(name="Train Sharpe", x=w["Test"], y=w["Train Sharpe"]),
                         go.Bar(name="Test Sharpe", x=w["Test"], y=w["Test Sharpe"])])
        fig.update_layout(barmode="group", title="Sharpe when tuning vs on unseen data, per window",
                          height=300, margin=dict(t=40, b=10))
        st.plotly_chart(fig, width="stretch")
        st.dataframe(w, width="stretch", hide_index=True)
        st.dataframe(res["summary"], width="content")

# ------------------------------------------------------------------ page 5
else:
    st.header("Cost calculator")
    st.caption("What one trade costs on NSE. Rates are approximate and set in config.py.")
    c = st.columns(4)
    side = c[0].radio("Side", ["BUY", "SELL"], horizontal=True)
    product = c[1].radio("Type", ["CNC", "MIS"], horizontal=True,
                         help="CNC = delivery (hold overnight). MIS = intraday (closed the same day).")
    qty = c[2].number_input("Quantity", 1, 100_000, 10)
    price = c[3].number_input("Price (Rs)", 1.0, 200_000.0, 1500.0)

    ch = charges(side, qty, price, product)
    value = qty * price
    m = st.columns(3)
    m[0].metric("Trade value", f"Rs {value:,.2f}")
    m[1].metric("Total charges", f"Rs {ch['total']:,.2f}", f"{ch['total'] / value:.3%} of value",
                delta_color="off")
    rt = charges("BUY", qty, price, product)["total"] + charges("SELL", qty, price, product)["total"]
    m[2].metric("Round trip (buy + sell)", f"Rs {rt:,.2f}", f"{rt / value:.3%} to break even",
                delta_color="off")
    names = {"brokerage": "Brokerage", "stt": "STT", "exchange": "Exchange charge", "sebi": "SEBI fee",
             "gst": "GST", "stamp": "Stamp duty", "dp": "DP charge"}
    st.dataframe(pd.DataFrame({"Charge": [names[k] for k in names], "Rs": [ch[k] for k in names]}),
                 hide_index=True, width="content")
