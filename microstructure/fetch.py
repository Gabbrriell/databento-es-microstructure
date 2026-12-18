"""Pull data from Databento, but always price the request first.

The first question most people have before pulling tick data is "what will
this cost me?", so every download goes through `quote()` and is refused if it
goes over the budget.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import databento as db

# Schemas this project uses:
#   mbp-10      top 10 price levels of the book, one record per book update
#   trades      every trade, with the aggressor side
#   ohlcv-1m    Databento's own 1-minute bars, used to reconcile ours
#   definition  instrument metadata (tick size etc.)
SCHEMAS = ["mbp-10", "trades", "ohlcv-1m", "definition"]


@dataclass
class Request:
    dataset: str
    symbol: str
    stype_in: str
    start: str  # ISO 8601, UTC
    end: str

    def tag(self) -> str:
        safe = self.symbol.replace(".", "_")
        return f"{self.dataset}_{safe}_{self.start[:16]}_{self.end[11:16]}".replace(":", "")


@dataclass
class Quote:
    schema: str
    cost_usd: float
    billable_bytes: int
    records: int


def client() -> db.Historical:
    key = os.environ.get("DATABENTO_API_KEY")
    if not key:
        raise SystemExit(
            "DATABENTO_API_KEY is not set. Grab a key from the Databento portal "
            "and export it (or put it in a .env file, see .env.example)."
        )
    return db.Historical(key)


def _window(req: Request, schema: str) -> tuple[str, str]:
    # Definitions are published at the start of the session, not continuously,
    # so ask for the whole day to be sure we get one.
    if schema == "definition":
        day = req.start[:10]
        return day, _next_day(day)
    return req.start, req.end


def _next_day(day: str) -> str:
    import pandas as pd

    return (pd.Timestamp(day) + pd.Timedelta(days=1)).strftime("%Y-%m-%d")


def quote(c: db.Historical, req: Request, schemas=SCHEMAS) -> list[Quote]:
    out = []
    for schema in schemas:
        start, end = _window(req, schema)
        kw = dict(dataset=req.dataset, symbols=req.symbol, stype_in=req.stype_in,
                  schema=schema, start=start, end=end)
        out.append(Quote(
            schema=schema,
            cost_usd=c.metadata.get_cost(**kw),
            billable_bytes=c.metadata.get_billable_size(**kw),
            records=c.metadata.get_record_count(**kw),
        ))
    return out


def fetch(c: db.Historical, req: Request, data_dir: str, max_cost: float,
          schemas=SCHEMAS) -> dict[str, Path]:
    """Download each schema to a local .dbn.zst file. Cached files are reused."""
    quotes = {q.schema: q for q in quote(c, req, schemas)}
    total = sum(q.cost_usd for q in quotes.values())
    if total > max_cost:
        raise SystemExit(
            f"Request would cost ${total:.2f}, over the ${max_cost:.2f} budget. "
            "Shorten the window or raise --max-cost."
        )

    Path(data_dir).mkdir(parents=True, exist_ok=True)
    paths = {}
    for schema in schemas:
        path = Path(data_dir) / f"{req.tag()}.{schema}.dbn.zst"
        if not path.exists():
            start, end = _window(req, schema)
            c.timeseries.get_range(
                dataset=req.dataset, symbols=req.symbol, stype_in=req.stype_in,
                schema=schema, start=start, end=end, path=path,
            )
        paths[schema] = path
    return paths
