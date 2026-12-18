"""Trade-level stats and our own 1-minute bars, reconciled against Databento's.

"Why don't my bars match yours?" is one of the most common market data support
questions, so this builds bars from raw trades and diffs them against the
vendor's ohlcv-1m schema. Usual culprits when they don't match: bucketing on
the wrong timestamp, labeling bars by their end instead of their start, or
filtering out some trade types.

Per Databento's OHLCV docs, bars are bucketed on the trades' ts_recv and the
bar's ts_event is the inclusive START of the interval. Intervals with no
trades produce no bar.
"""

from __future__ import annotations

import pandas as pd

# In Databento trades, `side` is the aggressor (the order that crossed the spread):
#   B = buyer lifted the offer, A = seller hit the bid, N = not specified
BUY, SELL = "B", "A"


def trade_summary(trades: pd.DataFrame) -> dict:
    size = trades["size"].astype(float)
    buy = size[trades["side"] == BUY].sum()
    sell = size[trades["side"] == SELL].sum()
    return {
        "trades": int(len(trades)),
        "volume": int(size.sum()),
        "vwap": float((trades["price"] * size).sum() / size.sum()) if size.sum() else None,
        "buy_volume": int(buy),
        "sell_volume": int(sell),
        "flow_imbalance": float((buy - sell) / (buy + sell)) if (buy + sell) else None,
        "avg_trade_size": float(size.mean()) if len(size) else None,
    }


def bars_from_trades(trades: pd.DataFrame, freq: str = "1min",
                     on: str = "ts_recv") -> pd.DataFrame:
    """OHLCV bars bucketed on `on` (ts_recv by default, like Databento's) and
    labeled by the bar's start time."""
    t = trades if trades.index.name == on else trades.set_index(on)
    t = t.sort_index()
    size = t["size"].astype(float)
    g = t["price"].resample(freq, label="left", closed="left")
    bars = pd.DataFrame({
        "open": g.first(),
        "high": g.max(),
        "low": g.min(),
        "close": g.last(),
        "volume": size.resample(freq, label="left", closed="left").sum(),
        "buy_volume": size.where(t["side"] == BUY, 0).resample(freq).sum(),
        "sell_volume": size.where(t["side"] == SELL, 0).resample(freq).sum(),
    })
    return bars.dropna(subset=["open"])


def reconcile_bars(ours: pd.DataFrame, theirs: pd.DataFrame) -> pd.DataFrame:
    """Join our bars with Databento's ohlcv-1m and flag any field that differs."""
    theirs = theirs.copy()
    if theirs.index.name != "ts_event":
        theirs.index = pd.to_datetime(theirs.index)
    cols = ["open", "high", "low", "close", "volume"]
    j = ours[cols].join(theirs[cols], how="outer", lsuffix="_ours", rsuffix="_db")
    for c in cols:
        j[f"{c}_match"] = (j[f"{c}_ours"] - j[f"{c}_db"]).abs() < 1e-9
    j["all_match"] = j[[f"{c}_match" for c in cols]].all(axis=1)
    return j
