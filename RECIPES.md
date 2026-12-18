# Recipes: questions people ask when they start with Databento

Short answers with code I wrote while building this project. All examples use
the Python client (`pip install databento`) and CME futures (`GLBX.MDP3`).

```python
import databento as db
client = db.Historical()  # reads DATABENTO_API_KEY from the environment
```

---

### 1. "How much will this request cost before I pull it?"

Ask the metadata endpoints first. They're free and don't download anything.

```python
kw = dict(dataset="GLBX.MDP3", symbols="ES.c.0", stype_in="continuous",
          schema="mbp-10", start="2026-11-18T14:30", end="2026-11-18T14:45")

client.metadata.get_cost(**kw)            # USD
client.metadata.get_billable_size(**kw)   # bytes
client.metadata.get_record_count(**kw)    # rows
```

`python run.py cost` in this repo does this for every schema it uses, and
`fetch` refuses anything over a budget you set.

### 2. "I want ES but I don't know which contract month"

Three ways to ask for symbols (`stype_in`):

| You want | symbols | stype_in |
|---|---|---|
| One specific contract | `ESZ6` | `raw_symbol` |
| Front month, rolled for you | `ES.c.0` (calendar), `ES.v.0` (by volume), `ES.n.0` (by open interest) | `continuous` |
| Every ES contract, including spreads | `ES.FUT` | `parent` |

`.c.1`, `.v.1` etc. give you the second contract. With continuous symbols the
data is still per real instrument, the symbol just maps to whichever contract
was front month at that time.

### 3. "What's the difference between ts_event and ts_recv?"

- `ts_event`: when the exchange's matching engine says it happened.
- `ts_recv`: when Databento's capture server received it.

For backtests, use `ts_recv` for anything that decides when you could have
acted. That's the earliest you could have known. `to_df()` uses `ts_recv` as
the index by default; `ts_event` is a column. `ts_in_delta` is how many
nanoseconds before `ts_recv` the exchange sent the message.

### 4. "Why are my prices huge integers?"

Prices are stored as fixed-point integers where 1 unit = 1e-9.
`to_df()` converts them to floats by default:

```python
store.to_df()                     # price 3702.75 (float)
store.to_df(price_type="fixed")   # price 3702750000000 (int64)
# 3702750000000 / 1e9 = 3702.75
```

Keep them as ints if you're comparing or hashing prices: floats can bite you
on equality checks.

### 5. "MBO, MBP-1, MBP-10, TBBO... which one do I need?"

| Schema | What you get | Good for |
|---|---|---|
| `mbo` | Every order add/cancel/modify, full depth, order IDs | Queue position, rebuilding the full book yourself |
| `mbp-10` | Top 10 price levels after every book change | Depth features, imbalance, liquidity analysis |
| `mbp-1` | Top of book after every change | Spread, L1 imbalance, quote-based signals |
| `tbbo` | Each trade plus the top of book right before it | Trade cost analysis, slippage |
| `trades` | Just trades, with aggressor side | Volume, VWAP, order flow |
| `ohlcv-1s/1m/1h/1d` | Bars | Charts, slower strategies |

Rule of thumb: pick the lightest schema that answers your question. MBO is
the biggest and most expensive by far.

### 6. "Why do I get several book records with the same timestamp?"

One market event (like a big order sweeping two levels) can produce several
records. Only the one with the `F_LAST` flag (bit 7, value 128) shows the
finished book. Drop the rest if you're computing book features, and drop
anything with `F_MAYBE_BAD_BOOK` (bit 2, value 4) too.

```python
F_LAST, F_MAYBE_BAD_BOOK = 1 << 7, 1 << 2
df = df[(df.flags & F_LAST != 0) & (df.flags & F_MAYBE_BAD_BOOK == 0)]
```

### 7. "My 1-minute bars don't match Databento's"

Check these in order:
1. Which timestamp are you bucketing on? Databento builds bars from the trades'
   `ts_recv`, so a trade matched at 14:30:59.9999 but received a hair later
   lands in the 14:31 bar.
2. Is your bar labeled by its **start**? Databento's `ts_event` on a bar is the
   inclusive start (14:30 = 14:30:00 up to 14:31:00).
3. Minutes with no trades produce no bar at all, they aren't zero-volume rows.
4. Volume can differ from exchange settlement numbers, which may include block
   trades and OTC deals.

`microstructure/trades.py` builds bars from raw trades and diffs them against
`ohlcv-1m` field by field (`results/bar_reconciliation.csv`).

### 8. "What does `side` mean on a trade?"

It's the aggressor, the side that crossed the spread:
`B` = a buyer lifted the offer, `A` = a seller hit the bid, `N` = not specified.
Summing size by side gives you buy vs sell pressure.

### 9. "15 minutes of MBP-10 blows up my RAM"

Stream it in chunks instead of loading everything:

```python
for chunk in store.to_df(count=500_000):
    process(chunk)
```

Also save the raw `.dbn.zst` file with `path=` on `get_range` so you never pay
to download the same data twice.
