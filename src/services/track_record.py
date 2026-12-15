"""Track record of top picks: log each pick, report how earlier picks did.

The log is a small CSV (``TRACK_RECORD_FILE``, default ``data/track_record.csv``)
with one row per pick: UTC date, time, ticker, score, price at the pick. The
GitHub workflow keeps it between runs on the ``bot-data`` branch.
"""

from __future__ import annotations

import csv
import logging
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, Iterable, List, Optional

logger = logging.getLogger(__name__)

FIELDS = ["date", "time", "code", "score", "price"]
DEFAULT_PATH = "data/track_record.csv"
WINDOW_DAYS = 30


@dataclass
class PickRecord:
    date: str
    time: str
    code: str
    score: int
    price: float


def load(path: str) -> List[PickRecord]:
    if not os.path.exists(path):
        return []
    records: List[PickRecord] = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                records.append(PickRecord(row["date"], row["time"], row["code"],
                                          int(row["score"]), float(row["price"])))
            except (KeyError, TypeError, ValueError):
                continue
    return records


def append(path: str, picks: Iterable, now: Optional[datetime] = None) -> int:
    """Append picks that have a price. Returns the number of rows written."""
    now = now or datetime.now(timezone.utc)
    rows = []
    for r in picks:
        price = getattr(r, "current_price", None)
        if not isinstance(price, (int, float)) or price <= 0:
            continue
        rows.append({"date": now.strftime("%Y-%m-%d"), "time": now.strftime("%H:%M"),
                     "code": str(r.code), "score": int(getattr(r, "sentiment_score", 0) or 0),
                     "price": f"{float(price):.4f}"})
    if not rows:
        return 0
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    new_file = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDS)
        if new_file:
            writer.writeheader()
        writer.writerows(rows)
    return len(rows)


def first_per_ticker(records: Iterable[PickRecord], since: date, before: date) -> List[PickRecord]:
    """The first pick of each ticker in [since, before): repeat picks are not counted twice."""
    seen: Dict[str, PickRecord] = {}
    for rec in sorted(records, key=lambda r: (r.date, r.time)):
        try:
            d = date.fromisoformat(rec.date)
        except ValueError:
            continue
        if since <= d < before and rec.code not in seen:
            seen[rec.code] = rec
    return list(seen.values())


def fetch_last_prices(codes: List[str]) -> Dict[str, float]:
    """Latest close per ticker via yfinance (one request)."""
    if not codes:
        return {}
    import yfinance as yf

    data = yf.download(codes, period="5d", interval="1d", group_by="ticker",
                       auto_adjust=False, progress=False, threads=False)
    prices: Dict[str, float] = {}
    for code in codes:
        try:
            frame = data[code] if len(codes) > 1 else data
            closes = frame["Close"].dropna()
            if len(closes):
                prices[code] = float(closes.iloc[-1])
        except Exception:
            continue
    return prices


def summary_line(
    records: List[PickRecord],
    today: date,
    known_prices: Optional[Dict[str, float]] = None,
    price_fetcher: Callable[[List[str]], Dict[str, float]] = fetch_last_prices,
) -> str:
    """One line on picks from the last WINDOW_DAYS days (today excluded), or ''."""
    picks = first_per_ticker(records, today - timedelta(days=WINDOW_DAYS), today)
    if not picks:
        return ""
    prices = dict(known_prices or {})
    missing = [p.code for p in picks if p.code not in prices]
    if missing:
        try:
            prices.update(price_fetcher(missing))
        except Exception as exc:
            logger.warning("Track record price fetch failed: %s", exc)
    moves = []
    for p in picks:
        now_price = prices.get(p.code)
        if now_price and p.price > 0:
            moves.append((p.code, (now_price / p.price - 1) * 100))
    if not moves:
        return ""
    avg = sum(m for _, m in moves) / len(moves)
    up = sum(1 for _, m in moves if m > 0)
    best = max(moves, key=lambda m: m[1])
    worst = min(moves, key=lambda m: m[1])
    line = (f"📈 Track record, last {WINDOW_DAYS} days: {len(moves)} picks, "
            f"{up} up, average {avg:+.1f}% since picked. Best {best[0]} {best[1]:+.1f}%")
    if len(moves) > 1:
        line += f", worst {worst[0]} {worst[1]:+.1f}%"
    return line + "."
