"""Static PNG charts. Light surface, recessive grid, one axis per chart."""

from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.dates as mdates  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

SURFACE = "#ffffff"
TEXT = "#191919"
TEXT_2 = "#666666"
GRID = "#e6e6e6"
BLUE = "#257de0"    # up / buy
RED = "#ec4647"     # down / sell
ORANGE = "#f47230"  # second series

plt.rcParams.update({
    "figure.facecolor": SURFACE,
    "axes.facecolor": SURFACE,
    "axes.edgecolor": GRID,
    "axes.labelcolor": TEXT_2,
    "axes.titlecolor": TEXT,
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.grid": True,
    "axes.axisbelow": True,
    "grid.color": GRID,
    "grid.linewidth": 0.8,
    "xtick.color": TEXT_2,
    "ytick.color": TEXT_2,
    "font.size": 10,
    "axes.spines.top": False,
    "axes.spines.right": False,
})


def imbalance_bars(tables: dict[str, pd.DataFrame], symbol: str, path: Path) -> None:
    """Small multiples: one panel per horizon, mean forward move by imbalance bucket."""
    n = len(tables)
    fig, axes = plt.subplots(1, n, figsize=(4.2 * n, 4.2), sharey=False)
    if n == 1:
        axes = [axes]
    for ax, (h, t) in zip(axes, tables.items()):
        vals = t["mean_ticks_demeaned"].fillna(0)
        colors = [BLUE if v >= 0 else RED for v in vals]
        x = range(len(vals))
        ax.bar(x, vals, color=colors, width=0.8, edgecolor=SURFACE, linewidth=2)
        ax.axhline(0, color=TEXT_2, linewidth=1)
        ax.set_xticks(list(x))
        mids = [(float(a) + float(b)) / 2 for a, b in (lbl.split(" to ") for lbl in t.index)]
        ax.set_xticklabels([f"{m:+.1f}" if i % 2 == 0 else "" for i, m in enumerate(mids)])
        ax.set_title(f"{h} ahead")
        ax.set_xlabel("L1 imbalance (ask-heavy  <->  bid-heavy)")
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("mid change vs average (ticks)")
    fig.suptitle(f"{symbol}: does book imbalance predict the next move?",
                 color=TEXT, fontsize=13, fontweight="bold")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def mid_vs_microprice(feat: pd.DataFrame, symbol: str, path: Path,
                      seconds: int = 10) -> None:
    """Zoom on the first `seconds` of the window: mid steps in ticks,
    microprice moves inside the spread ahead of it."""
    start = feat.index[0]
    w = feat.loc[start: start + pd.Timedelta(seconds=seconds)]
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.step(w.index, w["mid"], where="post", color=BLUE, linewidth=2, label="mid")
    ax.plot(w.index, w["microprice"], color=ORANGE, linewidth=1.2, label="microprice")
    ax.set_title(f"{symbol}: mid vs microprice, first {seconds}s", pad=28)
    ax.set_ylabel("price")
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def flow_bars(bars: pd.DataFrame, symbol: str, path: Path) -> None:
    """Per-minute aggressor volume: buys above zero, sells below."""
    fig, ax = plt.subplots(figsize=(10, 4.2))
    width = pd.Timedelta(seconds=45)
    ax.bar(bars.index, bars["buy_volume"], width=width, color=BLUE, label="buy aggressor",
           edgecolor=SURFACE, linewidth=2)
    ax.bar(bars.index, -bars["sell_volume"], width=width, color=RED, label="sell aggressor",
           edgecolor=SURFACE, linewidth=2)
    ax.axhline(0, color=TEXT_2, linewidth=1)
    ax.set_ylabel("contracts (sells shown negative)")
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2)
    ax.set_title(f"{symbol}: aggressor volume per minute", pad=28)
    ax.grid(axis="x", visible=False)
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)
