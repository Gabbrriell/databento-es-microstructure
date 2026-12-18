"""CLI entry point.

    python run.py cost       # price the request, download nothing
    python run.py fetch      # download (refuses if over --max-cost)
    python run.py analyze    # build features, stats and charts from local files
    python run.py all        # fetch + analyze
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import databento as db
import pandas as pd

from microstructure import config
from microstructure.book import iter_book_features
from microstructure.fetch import Request, client, fetch, quote, SCHEMAS
from microstructure.imbalance import imbalance_table, signal_stats
from microstructure.plots import flow_bars, imbalance_bars, mid_vs_microprice
from microstructure.trades import bars_from_trades, reconcile_bars, trade_summary


def load_dotenv(path: str = ".env") -> None:
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def build_request(a) -> Request:
    return Request(
        dataset=a.dataset, symbol=a.symbol, stype_in=a.stype_in,
        start=f"{a.date}T{a.start}:00", end=f"{a.date}T{a.end}:00",
    )


def local_paths(req: Request, data_dir: str) -> dict[str, Path]:
    return {s: Path(data_dir) / f"{req.tag()}.{s}.dbn.zst" for s in SCHEMAS}


def cmd_cost(a) -> None:
    req = build_request(a)
    qs = quote(client(), req)
    print(f"\n{req.dataset}  {req.symbol}  {req.start} -> {req.end} UTC\n")
    print(f"{'schema':<12}{'records':>12}{'size MB':>10}{'cost USD':>10}")
    for q in qs:
        print(f"{q.schema:<12}{q.records:>12,}{q.billable_bytes / 1e6:>10.1f}{q.cost_usd:>10.2f}")
    print(f"{'total':<34}{sum(q.cost_usd for q in qs):>10.2f}\n")


def cmd_fetch(a) -> dict[str, Path]:
    req = build_request(a)
    paths = fetch(client(), req, a.data_dir, a.max_cost)
    for s, p in paths.items():
        print(f"{s:<12} {p}")
    return paths


def tick_size(def_path: Path, fallback: float | None) -> float:
    if fallback:
        return fallback
    d = db.DBNStore.from_file(def_path).to_df()
    return float(d["min_price_increment"].iloc[-1])


def analyze(paths: dict[str, Path], symbol: str, out_dir: str, tick: float | None,
            horizons: list[str], levels: int) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    tick = tick_size(paths["definition"], tick)

    store = db.DBNStore.from_file(paths["mbp-10"])
    feat = pd.concat(list(iter_book_features(store, tick, levels))).sort_index()

    spread = feat["spread_ticks"].value_counts(normalize=True).sort_index() * 100

    tables, stats = {}, []
    for h in horizons:
        t = imbalance_table(feat, h, tick)
        t.to_csv(out / f"imbalance_{h}.csv")
        tables[h] = t
        stats.append(signal_stats(feat, h, tick))

    trades = db.DBNStore.from_file(paths["trades"]).to_df()
    bars = bars_from_trades(trades)
    theirs = db.DBNStore.from_file(paths["ohlcv-1m"]).to_df()
    recon = reconcile_bars(bars, theirs)
    recon.to_csv(out / "bar_reconciliation.csv")

    imbalance_bars(tables, symbol, out / "imbalance_vs_forward_move.png")
    mid_vs_microprice(feat, symbol, out / "mid_vs_microprice.png")
    flow_bars(bars, symbol, out / "aggressor_flow.png")

    summary = {
        "symbol": symbol,
        "tick_size": tick,
        "window_utc": [str(feat.index[0]), str(feat.index[-1])],
        "book_states": int(len(feat)),
        "spread_pct_of_states": {f"{int(k)} tick": round(float(v), 2) for k, v in spread.items()},
        "signal": stats,
        "trades": trade_summary(trades),
        "bars_reconciled": f"{int(recon['all_match'].sum())}/{len(recon)} match",
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(json.dumps(summary, indent=2))
    return summary


def cmd_analyze(a, paths=None) -> None:
    paths = paths or local_paths(build_request(a), a.data_dir)
    missing = [str(p) for p in paths.values() if not p.exists()]
    if missing:
        raise SystemExit("Missing data files, run `python run.py fetch` first:\n  " + "\n  ".join(missing))
    analyze(paths, a.symbol, a.out_dir, a.tick, a.horizons, a.levels)


def main() -> None:
    load_dotenv()
    p = argparse.ArgumentParser(description="ES order book microstructure with Databento")
    p.add_argument("command", choices=["cost", "fetch", "analyze", "all"])
    p.add_argument("--dataset", default=config.DATASET)
    p.add_argument("--symbol", default=config.SYMBOL)
    p.add_argument("--stype-in", default=config.STYPE_IN)
    p.add_argument("--date", default=config.DATE, help="YYYY-MM-DD")
    p.add_argument("--start", default=config.START, help="HH:MM UTC")
    p.add_argument("--end", default=config.END, help="HH:MM UTC")
    p.add_argument("--max-cost", type=float, default=config.MAX_COST_USD)
    p.add_argument("--tick", type=float, default=None, help="override tick size")
    p.add_argument("--horizons", nargs="+", default=config.HORIZONS)
    p.add_argument("--levels", type=int, default=config.DEPTH_LEVELS)
    p.add_argument("--data-dir", default=config.DATA_DIR)
    p.add_argument("--out-dir", default=config.OUT_DIR)
    a = p.parse_args()

    if a.command == "cost":
        cmd_cost(a)
    elif a.command == "fetch":
        cmd_fetch(a)
    elif a.command == "analyze":
        cmd_analyze(a)
    else:
        cmd_analyze(a, cmd_fetch(a))


if __name__ == "__main__":
    main()
