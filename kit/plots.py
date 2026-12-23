"""
kit/plots.py - the three charts a judge looks at: growth, pain, and consistency.

  equity()        growth of the money, log scale (equal % moves look equal at any height)
  drawdowns()     how far below the last peak, every day (the pain an investor actually feels)
  rolling_sharpe() one-year Sharpe ratio, rolling: is the edge steady or one lucky year?

CODING IDEAS: matplotlib's object API (fig, ax), returning the figure so the notebook shows it.
STOCK IDEAS: log scale, underwater chart, rolling statistics.
"""
from __future__ import annotations

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import numpy as np

from kit.exam import YEAR, drawdown

COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17"]   # fixed order, colour-blind checked


def _style(ax, title, ylabel):
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold")
    ax.set_ylabel(ylabel)
    ax.grid(alpha=0.25)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.legend(frameon=False)


def equity(results, title="Growth of the account (log scale)"):
    fig, ax = plt.subplots(figsize=(10, 4.2))
    for k, r in enumerate(results):
        ax.plot(r.equity.index, r.equity / r.equity.iloc[0], label=r.name, color=COLORS[k % len(COLORS)],
                lw=2 if k == 0 else 1.4)
    ax.set_yscale("log")
    _style(ax, title, "value of 1 invested")
    fig.tight_layout()
    return fig


def drawdowns(results, title="Drawdown: distance below the previous peak"):
    fig, ax = plt.subplots(figsize=(10, 3.4))
    for k, r in enumerate(results):
        d = drawdown(r.equity) * 100
        ax.plot(d.index, d, label=f"{r.name} (worst {d.min():.1f}%)", color=COLORS[k % len(COLORS)], lw=1.3)
        if k == 0:
            ax.fill_between(d.index, d, 0, color=COLORS[0], alpha=0.15)
    _style(ax, title, "% below peak")
    ax.legend(frameon=False, loc="upper center", bbox_to_anchor=(0.5, -0.08), ncols=len(results))
    fig.tight_layout()
    return fig


def rolling_sharpe(results, window=YEAR, title="Rolling one-year Sharpe ratio"):
    fig, ax = plt.subplots(figsize=(10, 3.4))
    for k, r in enumerate(results):
        x = r.returns
        s = x.rolling(window).mean() / x.rolling(window).std() * np.sqrt(YEAR)
        ax.plot(s.index, s, label=r.name, color=COLORS[k % len(COLORS)], lw=1.3)
    ax.axhline(0, color="black", lw=0.8)
    _style(ax, title, "Sharpe (1 year)")
    fig.tight_layout()
    return fig


def heatmap(table, title="Settings stability (development only)", fmt="{:.2f}"):
    """Colour grid of a sensitivity() table. Look for a broad hill, not one bright cell."""
    fig, ax = plt.subplots(figsize=(1.3 * table.shape[1] + 3, 0.6 * table.shape[0] + 1.8))
    im = ax.imshow(table.to_numpy(float), cmap="Blues", aspect="auto")
    ax.set_xticks(range(table.shape[1]), [str(c) for c in table.columns])
    ax.set_yticks(range(table.shape[0]), [str(r) for r in table.index])
    ax.set_xlabel(str(table.columns.name))
    ax.set_ylabel(str(table.index.name))
    mid = np.nanmean(table.to_numpy(float))
    for (r, c), v in np.ndenumerate(table.to_numpy(float)):
        ax.text(c, r, fmt.format(v), ha="center", va="center", color="white" if v > mid else "black")
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold")
    fig.colorbar(im, ax=ax, shrink=0.8)
    fig.tight_layout()
    return fig


def invested(strategy, result, title="How much of the money was invested, and when it was cut"):
    """The brake at work: share of the account in assets at each close."""
    fig, ax = plt.subplots(figsize=(10, 2.8))
    e = result.exposure * 100
    ax.fill_between(e.index, e, 0, color=COLORS[0], alpha=0.25, lw=0)
    ax.plot(e.index, e, color=COLORS[0], lw=1.2)
    ax.axhline(e.mean(), color="#666666", lw=1.5, ls=(0, (6, 4)))
    ax.text(e.index[0], e.mean(), f"average {e.mean():.0f}%", ha="left", va="center", color="#191919",
            bbox=dict(facecolor="white", edgecolor="none", pad=2))
    ax.set_ylim(0, 105)
    ax.set_title(title, loc="left", fontsize=12, fontweight="bold")
    ax.set_ylabel("% invested")
    ax.grid(alpha=0.25)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    fig.tight_layout()
    return fig


def best_worst(close, ranks, days=252, n=3):
    """Small charts of the n strongest and n weakest assets by the ranking score, same scale, start = 100."""
    order = ranks.dropna().sort_values(ascending=False)
    names = list(order.index[:n]) + list(order.index[-n:])
    x = close[names].tail(days).ffill()
    x = x / x.bfill().iloc[0] * 100
    fig, axes = plt.subplots(2, n, figsize=(10, 4.6), sharex=True, sharey=True)
    for k, a in enumerate(names):
        ax = axes[k // n, k % n]
        ax.axhline(100, color="#666666", lw=0.8)
        ax.plot(x.index, x[a], color=COLORS[0] if k < n else COLORS[1], lw=2)
        ax.set_title(f"{a}  {x[a].iloc[-1] - 100:+.0f}%", loc="left", fontsize=10)
        ax.xaxis.set_major_locator(mdates.AutoDateLocator(maxticks=4))
        ax.xaxis.set_major_formatter(mdates.DateFormatter("%b %y"))
        ax.grid(alpha=0.25)
        ax.tick_params(labelsize=8)
        for s in ("top", "right"):
            ax.spines[s].set_visible(False)
    axes[0, 0].set_ylabel(f"best {n}")
    axes[1, 0].set_ylabel(f"worst {n}")
    fig.suptitle(f"Strongest and weakest by momentum score, last {days} days (start = 100)", x=0.01, ha="left",
                 fontsize=12, fontweight="bold")
    fig.tight_layout()
    return fig
