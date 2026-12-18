"""Tests run without an API key.

tests/data holds the small GLBX.MDP3 sample files that ship with
databento-python (Apache-2.0), so the parsing path is tested on real DBN
files. The math is tested on small hand-built books where the answer is known.
"""

from pathlib import Path

import databento as db
import numpy as np
import pandas as pd
import pytest

from microstructure.book import F_LAST, F_MAYBE_BAD_BOOK, book_features
from microstructure.imbalance import add_forward_mid, imbalance_table, signal_stats
from microstructure.trades import bars_from_trades, reconcile_bars, trade_summary

DATA = Path(__file__).parent / "data"
TICK = 0.25


def sample(schema):
    return db.DBNStore.from_file(DATA / f"test_data.{schema}.dbn.zst").to_df()


def fake_book(bids, asks, bsz, asz, flags=None, start="2026-01-01 14:30", step="10ms"):
    n = len(bids)
    idx = pd.date_range(start, periods=n, freq=step, tz="UTC", name="ts_recv")
    df = pd.DataFrame(index=idx)
    df["flags"] = flags if flags is not None else [F_LAST] * n
    for i in range(10):
        df[f"bid_px_{i:02d}"] = np.array(bids) - i * TICK
        df[f"ask_px_{i:02d}"] = np.array(asks) + i * TICK
        df[f"bid_sz_{i:02d}"] = bsz
        df[f"ask_sz_{i:02d}"] = asz
    return df


# --- real sample files -------------------------------------------------------

def test_sample_mbp10_parses():
    feat = book_features(sample("mbp-10"), TICK)
    assert len(feat) > 0
    assert (feat["spread_ticks"] >= 1).all()
    assert feat["imb_l1"].between(-1, 1).all()
    assert ((feat["microprice"] >= feat["bid"]) & (feat["microprice"] <= feat["ask"])).all()


def test_sample_tick_size_from_definition():
    assert sample("definition")["min_price_increment"].iloc[-1] == TICK


def test_sample_trades_summary():
    s = trade_summary(sample("trades"))
    assert s["trades"] == 4
    assert s["buy_volume"] + s["sell_volume"] <= s["volume"]


# --- book math -----------------------------------------------------------------

def test_imbalance_and_microprice_math():
    f = book_features(fake_book([100.0], [100.25], [30], [10]), TICK)
    row = f.iloc[0]
    assert row["mid"] == 100.125
    assert row["spread_ticks"] == 1
    assert row["imb_l1"] == pytest.approx(0.5)        # (30-10)/40
    # heavy bid -> microprice leans toward the ask
    assert row["microprice"] == pytest.approx((100.0 * 10 + 100.25 * 30) / 40)


def test_drops_unfinished_and_bad_book_records():
    df = fake_book([100.0] * 3, [100.25] * 3, [5] * 3, [5] * 3,
                   flags=[0, F_LAST | F_MAYBE_BAD_BOOK, F_LAST])
    assert len(book_features(df, TICK)) == 1


def test_drops_crossed_or_one_sided_books():
    df = fake_book([100.0, 100.5, np.nan], [100.25, 100.25, 100.25], [5] * 3, [5] * 3)
    assert len(book_features(df, TICK)) == 1


# --- forward move / signal -------------------------------------------------------

def test_forward_mid_uses_last_state_at_or_before_horizon():
    # mid ticks up by one tick on every 10ms update
    bids = [100 + i * TICK for i in range(6)]
    f = book_features(fake_book(bids, [b + TICK for b in bids], [5] * 6, [5] * 6), TICK)
    fwd = add_forward_mid(f, "20ms", TICK)
    assert fwd.iloc[0] == pytest.approx(2.0)
    assert fwd.iloc[-1] != fwd.iloc[-1]  # NaN: horizon runs past the data


def test_imbalance_signal_detected_on_planted_pattern():
    # heavy bid always followed by an uptick, heavy ask by a downtick
    rng = np.random.default_rng(0)
    bid, bids, asks, bsz, asz = 100.0, [], [], [], []
    for _ in range(2000):
        heavy_bid = rng.random() < 0.5
        bids.append(bid); asks.append(bid + TICK)
        bsz.append(40 if heavy_bid else 5); asz.append(5 if heavy_bid else 40)
        bid += TICK if heavy_bid else -TICK
    f = book_features(fake_book(bids, asks, bsz, asz), TICK)
    t = imbalance_table(f, "10ms", TICK)
    assert t.loc["+0.6 to +0.8", "mean_ticks"] == pytest.approx(1.0)
    assert t.loc["-0.8 to -0.6", "mean_ticks"] == pytest.approx(-1.0)
    s = signal_stats(f, "10ms", TICK)
    assert s["corr_imb_l1"] > 0.99
    assert s["mae_ticks_microprice"] < s["mae_ticks_mid"]


# --- bars ---------------------------------------------------------------------------

def test_bars_reconcile_when_identical():
    ts = pd.date_range("2026-01-01 14:30", periods=6, freq="20s", tz="UTC")
    trades = pd.DataFrame({"ts_recv": ts, "price": [1, 2, 3, 4, 5, 6.0],
                           "size": [1, 1, 2, 1, 1, 3], "side": list("BABABN")})
    ours = bars_from_trades(trades)
    theirs = ours[["open", "high", "low", "close", "volume"]].copy()
    assert reconcile_bars(ours, theirs)["all_match"].all()
    assert ours["volume"].tolist() == [4, 5]
    assert ours["buy_volume"].tolist() == [3, 1]
