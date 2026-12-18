"""Order book features from MBP-10 data.

A few details that are easy to get wrong:

* One market event (say, a big order sweeping two levels) can produce several
  MBP records with the same timestamp. Only the record with the F_LAST flag
  shows the finished book, so the rest are dropped. Otherwise you'd be reading
  a half-updated book.
* Records flagged F_MAYBE_BAD_BOOK are dropped too (gap recovery etc.).
* The index is ts_recv (when Databento's capture server saw the packet), not
  ts_event (exchange matching engine time). For anything forward-looking,
  ts_recv is the honest choice: it's the earliest time you could have acted.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

F_LAST = 1 << 7            # last record of an event for this instrument
F_MAYBE_BAD_BOOK = 1 << 2  # book may be inconsistent, e.g. during recovery


def clean_book(df: pd.DataFrame) -> pd.DataFrame:
    flags = df["flags"].astype("uint8")
    keep = ((flags & F_LAST) != 0) & ((flags & F_MAYBE_BAD_BOOK) == 0)
    return df.loc[keep]


def book_features(df: pd.DataFrame, tick: float, levels: int = 5) -> pd.DataFrame:
    """Turn raw MBP-10 rows into one row of features per finished book state.

    Columns:
        bid, ask, mid       best prices and their midpoint
        spread_ticks        ask - bid, in ticks
        imb_l1              (bid_sz - ask_sz) / (bid_sz + ask_sz), top level only, -1..1
        imb_depth           same, summed over the top `levels` levels
        microprice          size-weighted mid: leans toward the side with less size
    """
    df = clean_book(df)
    bid, ask = df["bid_px_00"], df["ask_px_00"]
    bsz = df["bid_sz_00"].astype(float)
    asz = df["ask_sz_00"].astype(float)

    bdepth = sum(df[f"bid_sz_{i:02d}"].astype(float) for i in range(levels))
    adepth = sum(df[f"ask_sz_{i:02d}"].astype(float) for i in range(levels))

    out = pd.DataFrame(index=df.index)
    out["bid"] = bid
    out["ask"] = ask
    out["mid"] = (bid + ask) / 2
    out["spread_ticks"] = np.round((ask - bid) / tick)
    out["bid_sz"] = bsz
    out["ask_sz"] = asz
    out["imb_l1"] = (bsz - asz) / (bsz + asz)
    out["imb_depth"] = (bdepth - adepth) / (bdepth + adepth)
    out["microprice"] = (bid * asz + ask * bsz) / (bsz + asz)

    # A one-sided or crossed book has no meaningful mid
    valid = bid.notna() & ask.notna() & (ask > bid) & (bsz > 0) & (asz > 0)
    return out.loc[valid]


def iter_book_features(store, tick: float, levels: int = 5, chunk: int = 500_000):
    """Same as book_features, but streams a DBNStore in chunks to keep memory flat.

    15 minutes of ES MBP-10 is millions of rows x ~70 columns, which is a lot
    of RAM for a laptop if you load it all at once.
    """
    for part in store.to_df(count=chunk):
        if len(part):
            yield book_features(part, tick, levels)
