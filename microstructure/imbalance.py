"""Does top-of-book imbalance tell you where the mid goes next?

For each book state at time t, look up the mid at t + h (last book state at or
before t + h) and measure the change in ticks. Then group by imbalance bucket.

If imbalance carries information, heavy-bid books (imbalance near +1) should
be followed by upticks and heavy-ask books by downticks. This is a classic
result for large-tick futures like ES, where the spread is almost always one
tick and queue sizes are the main thing that moves.

Caveat worth saying out loud: overlapping horizons mean neighboring samples
are not independent, so the n per bucket overstates how much evidence there
really is. This is a descriptive check, not a trading strategy.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

BINS = np.linspace(-1, 1, 11)  # ten equal-width buckets


def add_forward_mid(feat: pd.DataFrame, horizon: str, tick: float) -> pd.Series:
    """Mid change in ticks from t to t + horizon."""
    feat = feat.sort_index()
    left = pd.DataFrame({"t_fwd": feat.index + pd.Timedelta(horizon)})
    right = pd.DataFrame({"t_fwd": feat.index, "mid_fwd": feat["mid"].to_numpy()})
    m = pd.merge_asof(left, right, on="t_fwd", direction="backward")
    fwd = (m["mid_fwd"].to_numpy() - feat["mid"].to_numpy()) / tick
    s = pd.Series(fwd, index=feat.index, name=f"fwd_{horizon}")
    # Drop the tail where t + h runs past the end of the data
    return s.where(feat.index + pd.Timedelta(horizon) <= feat.index[-1])


def imbalance_table(feat: pd.DataFrame, horizon: str, tick: float,
                    col: str = "imb_l1") -> pd.DataFrame:
    fwd = add_forward_mid(feat, horizon, tick)
    d = pd.DataFrame({"imb": feat[col], "fwd": fwd}).dropna()
    d["bucket"] = pd.cut(d["imb"], BINS, include_lowest=True)
    t = d.groupby("bucket", observed=False)["fwd"].agg(
        n="count",
        mean_ticks="mean",
        pct_up=lambda x: (x > 0).mean() * 100,
        pct_down=lambda x: (x < 0).mean() * 100,
    )
    # Subtract the overall average move so a trending window doesn't make every
    # bucket look bullish (or bearish). What's left is the part tied to imbalance.
    t["mean_ticks_demeaned"] = t["mean_ticks"] - d["fwd"].mean()
    t.index = [f"{iv.left:+.1f} to {iv.right:+.1f}" for iv in t.index]
    return t


def signal_stats(feat: pd.DataFrame, horizon: str, tick: float) -> dict:
    """Headline numbers: correlation of imbalance with the forward move, and
    whether microprice beats mid as a guess of the future mid."""
    fwd = add_forward_mid(feat, horizon, tick)
    d = feat.assign(fwd=fwd).dropna(subset=["fwd"])
    future_mid = d["mid"] + d["fwd"] * tick
    err_mid = (future_mid - d["mid"]).abs().mean() / tick
    err_micro = (future_mid - d["microprice"]).abs().mean() / tick
    return {
        "horizon": horizon,
        "samples": int(len(d)),
        "corr_imb_l1": float(d["imb_l1"].corr(d["fwd"])),
        "corr_imb_depth": float(d["imb_depth"].corr(d["fwd"])),
        "pct_unchanged": float((d["fwd"] == 0).mean() * 100),
        "mae_ticks_mid": float(err_mid),
        "mae_ticks_microprice": float(err_micro),
    }
