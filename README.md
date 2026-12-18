# databento-es-microstructure

Does the order book tell you where ES goes next? A small project using
[Databento](https://databento.com)'s Python client and CME Globex data to
find out, plus a set of answers to the questions people usually hit when they
start working with tick data.

![tests](https://github.com/Gabbrriell/databento-es-microstructure/actions/workflows/tests.yml/badge.svg)

## What it does

1. **Prices the request before pulling anything.** `python run.py cost`
   shows records, size and USD cost per schema. `fetch` refuses anything over
   a budget (default $5) so you never get surprised.
2. **Pulls 15 minutes of front-month E-mini S&P 500 (`ES.c.0`)** around the
   US cash open: MBP-10 book data, trades, Databento's 1-minute bars, and the
   instrument definition (for tick size, instead of hardcoding 0.25).
3. **Builds book features** from MBP-10: mid, spread in ticks, top-of-book
   imbalance, 5-level depth imbalance, microprice.
4. **Tests whether imbalance predicts the next move.** For every book state,
   it looks at the mid 100ms, 1s and 10s later and groups the result by
   imbalance bucket. It also checks whether microprice is a better guess of
   the future mid than the plain mid.
5. **Rebuilds 1-minute bars from raw trades and reconciles them** against
   Databento's own `ohlcv-1m`, field by field. "Why don't my bars match
   yours?" is one of the most common market data support questions, so I
   wanted the check built in.
6. **Writes charts and a JSON summary** to `results/`.

## Run it

```bash
git clone https://github.com/Gabbrriell/databento-es-microstructure
cd databento-es-microstructure
pip install -r requirements.txt
cp .env.example .env        # (Windows: copy .env.example .env) then paste your key in

python run.py cost          # see what it costs first
python run.py all           # fetch + analyze
```

New Databento accounts get free historical credits, which covers this easily.

Change the window or instrument from the CLI:

```bash
python run.py all --date 2026-11-19 --start 14:30 --end 14:45
python run.py all --symbol NQ.c.0
python run.py all --horizons 50ms 500ms 5s
```

Tests run without an API key, on the small real DBN sample files that ship
with databento-python:

```bash
python -m pytest -q
```

## Results

Run on **ES.c.0, 2026-11-18, 14:30-14:45 UTC** (first 15 minutes of the US
cash session): 1.65M finished book states, 63,884 trades, ~150k contracts.

![imbalance vs forward move](results/imbalance_vs_forward_move.png)
![mid vs microprice](results/mid_vs_microprice.png)
![aggressor flow](results/aggressor_flow.png)

| | 100ms | 1s | 10s |
|---|---|---|---|
| corr(L1 imbalance, forward move) | **0.187** | 0.067 | 0.018 |
| corr(5-level imbalance, forward move) | 0.107 | 0.041 | -0.030 |
| % of samples with no mid change | 29.9% | 9.9% | 3.1% |
| avg error vs future mid, mid (ticks) | 0.882 | 2.732 | 9.187 |
| avg error vs future mid, microprice (ticks) | 0.907 | 2.739 | 9.190 |

Other numbers: spread was 1 tick 90.4% of the time and 2 ticks 9.6%.
Aggressor flow was nearly balanced (74.0k buy vs 76.0k sell, -1.3% imbalance).
My bars from raw trades matched Databento's `ohlcv-1m` on **15/15 minutes**.

What I take from it:

- **Top-of-book imbalance does carry information, but it fades fast.** A
  correlation of 0.19 at 100ms is a real signal for something this noisy. By
  1s it's a third of that, and by 10s it's basically gone. That fits ES being
  a large-tick market: with the spread pinned at one tick, queue sizes at the
  touch are what decide the next move.
- **The edge itself doesn't shrink much, the noise around it grows.** In the
  chart, the most bid-heavy bucket is followed by about +0.4 ticks vs average
  at both 100ms and 1s (mirror image on the ask side). The correlation drops
  because a 1s or 10s window adds a lot of unrelated movement on top. By 10s
  the buckets stop lining up neatly.
- **The top level beats the top five.** Adding depth made it worse at every
  horizon, and at 10s it even flipped sign. The orders furthest from the
  touch are more likely to get pulled before they matter.
- **The size-weighted "microprice" did NOT beat the mid**, at any horizon.
  (Strictly, what I compute is the weighted mid-price.) That surprised me at
  first, but it lines up with Stoikov's 2018 micro-price paper, which calls
  the weighted mid noisy and builds an adjusted estimator instead. Part of it is also the metric: at 100ms the mid
  doesn't move 30% of the time, and average absolute error rewards guessing
  "no change". Next step would be implementing Stoikov's micro-price and
  scoring with squared error too.
- **Bucketing bars on `ts_recv` was the right call.** All 15 bars matched
  Databento's field for field, which confirms how their OHLCV is built.

## Things I had to get right

These are the details that quietly break this kind of analysis:

- **Only finished book states.** One event can produce several MBP records with
  the same timestamp. Only the one flagged `F_LAST` is the complete book, so
  the rest get dropped (plus anything flagged `F_MAYBE_BAD_BOOK`).
- **`ts_recv`, not `ts_event`, for anything forward-looking.** `ts_recv` is
  when the data actually arrived, so it's the earliest you could have acted.
  Using exchange time would leak a tiny bit of the future.
- **De-meaned forward moves.** If the market trends during the window, every
  imbalance bucket looks bullish. The chart subtracts the average move so
  what's left is the part tied to imbalance. Raw numbers are still in the CSVs.
- **Bars bucketed on `ts_recv` and labeled by their start**, which is how
  Databento builds `ohlcv-1m`. Get either one wrong and a few trades near the
  minute boundary land in the wrong bar.
- **Streaming MBP-10 in chunks.** 15 minutes of ES depth is millions of rows
  by ~70 columns. Loading it in one go is a lot of RAM for a laptop.
- **Honest caveat:** forward windows overlap, so neighboring samples aren't
  independent and the counts overstate the evidence. This is a descriptive
  look at microstructure, not a trading strategy.

## Recipes

[`RECIPES.md`](RECIPES.md) answers the questions I hit (and that I'd expect
anyone new to Databento to ask): what a request costs before pulling it,
continuous vs parent vs raw symbols, `ts_event` vs `ts_recv`, fixed-point
prices, which schema to pick, why bars don't match, what `side` means on a
trade, and handling big files.

## Layout

```
run.py                      CLI: cost / fetch / analyze / all
microstructure/
  config.py                 defaults (dataset, symbol, window, budget)
  fetch.py                  cost check + cached downloads
  book.py                   MBP-10 -> book features
  imbalance.py              forward moves, imbalance buckets, signal stats
  trades.py                 trade stats, bars from trades, reconciliation
  plots.py                  charts
tests/                      pytest, runs on real sample DBN files, no key needed
RECIPES.md                  common questions with code
```
