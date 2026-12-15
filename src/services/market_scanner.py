# -*- coding: utf-8 -*-
"""Pre-analysis market scanner for DAX 40 and Nasdaq 100.

The scanner downloads recent daily bars for a fixed index universe in one
Yahoo Finance batch request, picks the biggest movers of the latest session and
prints them as a comma-separated stock list. The GitHub Actions workflow appends
that list to ``STOCK_LIST`` so movers outside the personal watchlist also get a
full analysis.

Selection rule (per symbol, latest bar vs the previous close):
- absolute change >= ``SCANNER_MIN_MOVE_PCT`` (default 4%), or
- absolute change >= half of that threshold with volume >= ``SCANNER_MIN_VOLUME_RATIO``
  (default 2.5x) times the 20-day average volume.
Candidates are ranked by absolute change and capped at ``SCANNER_MAX_PICKS``
(default 5). Symbols already in the watchlist are skipped.

Index membership changes a few times a year; symbols that Yahoo no longer
returns are skipped. Update the lists below when an index is reshuffled.

Usage: ``python -m src.services.market_scanner --exclude "AAPL,SAP.DE"``
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import sys
from dataclasses import dataclass
from typing import Iterable, List, Optional, Sequence

logger = logging.getLogger(__name__)

# DAX 40 members (Xetra symbols on Yahoo Finance).
DAX40: Sequence[str] = (
    "ADS.DE", "AIR.DE", "ALV.DE", "BAS.DE", "BAYN.DE", "BEI.DE", "BMW.DE", "BNR.DE",
    "CBK.DE", "CON.DE", "DB1.DE", "DBK.DE", "DHL.DE", "DTE.DE", "DTG.DE", "ENR.DE",
    "EOAN.DE", "FRE.DE", "G1A.DE", "HEI.DE", "HEN3.DE", "HNR1.DE", "IFX.DE", "MBG.DE",
    "MRK.DE", "MTX.DE", "MUV2.DE", "P911.DE", "PAH3.DE", "QIA.DE", "RHM.DE", "RWE.DE",
    "SAP.DE", "SHL.DE", "SIE.DE", "SRT3.DE", "SY1.DE", "VNA.DE", "VOW3.DE", "ZAL.DE",
)

# Nasdaq 100 members (US symbols on Yahoo Finance).
NASDAQ100: Sequence[str] = (
    "AAPL", "ABNB", "ADBE", "ADI", "ADP", "ADSK", "AEP", "AMAT", "AMD", "AMGN",
    "AMZN", "APP", "ARM", "ASML", "AVGO", "AXON", "AZN", "BIIB", "BKNG",
    "BKR", "CCEP", "CDNS", "CDW", "CEG", "CHTR", "CMCSA", "COST", "CPRT", "CRWD",
    "CSCO", "CSGP", "CSX", "CTAS", "CTSH", "DASH", "DDOG", "DXCM", "EXC",
    "FANG", "FAST", "FTNT", "GEHC", "GFS", "GILD", "GOOG", "GOOGL", "HON", "IDXX",
    "INTC", "INTU", "ISRG", "KDP", "KHC", "KLAC", "LIN", "LRCX", "LULU", "MAR",
    "MCHP", "MDLZ", "MELI", "META", "MNST", "MRVL", "MSFT", "MSTR", "MU", "NFLX",
    "NVDA", "NXPI", "ODFL", "ON", "ORLY", "PANW", "PAYX", "PCAR", "PDD", "PEP",
    "PLTR", "PYPL", "QCOM", "REGN", "ROP", "ROST", "SBUX", "SHOP", "SNPS", "TEAM",
    "TMUS", "TSLA", "TTD", "TTWO", "TXN", "VRSK", "VRTX", "WDAY", "XEL", "ZS",
)

DEFAULT_MIN_MOVE_PCT = 4.0
DEFAULT_MIN_VOLUME_RATIO = 2.5
DEFAULT_MAX_PICKS = 25


@dataclass(frozen=True)
class Mover:
    symbol: str
    change_pct: float
    volume_ratio: Optional[float]
    momentum: Optional[float] = None


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "") or default)
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, "") or default)
    except ValueError:
        return default


def parse_symbols(raw: str) -> List[str]:
    return [item.strip().upper() for item in (raw or "").split(",") if item.strip()]


def measure_move(closes: Sequence[float], volumes: Sequence[float]) -> Optional[Mover]:
    """Return change of the last bar vs the previous close, plus volume ratio."""
    pairs = [
        (float(c), float(v) if v is not None else float("nan"))
        for c, v in zip(closes, volumes)
        if c is not None and not math.isnan(float(c))
    ]
    if len(pairs) < 2:
        return None
    prev_close, last_close = pairs[-2][0], pairs[-1][0]
    if prev_close <= 0:
        return None
    change_pct = (last_close / prev_close - 1.0) * 100.0
    history = [v for _, v in pairs[-21:-1] if not math.isnan(v) and v > 0]
    last_volume = pairs[-1][1]
    volume_ratio: Optional[float] = None
    if history and not math.isnan(last_volume):
        volume_ratio = last_volume / (sum(history) / len(history))
    return Mover(symbol="", change_pct=change_pct, volume_ratio=volume_ratio)


def momentum_score(closes: Sequence[float]) -> Optional[float]:
    """Cheap upward-momentum score from daily closes (higher = stronger uptrend).

    5-day return in %, plus 2 points each for close above the 20-day average,
    20-day average above the 50-day average, and a rising 20-day average.
    """
    values = [float(c) for c in closes if c is not None and not math.isnan(float(c))]
    if len(values) < 25:
        return None
    last = values[-1]
    ma20 = sum(values[-20:]) / 20
    ma20_prev = sum(values[-25:-5]) / 20
    window50 = values[-50:]
    ma50 = sum(window50) / len(window50)
    base = values[-6]
    if base <= 0:
        return None
    score = (last / base - 1.0) * 100.0
    score += 2.0 if last > ma20 else 0.0
    score += 2.0 if ma20 > ma50 else 0.0
    score += 2.0 if ma20 > ma20_prev else 0.0
    return score


def select_movers(
    movers: Iterable[Mover],
    *,
    exclude: Iterable[str] = (),
    min_move_pct: float = DEFAULT_MIN_MOVE_PCT,
    min_volume_ratio: float = DEFAULT_MIN_VOLUME_RATIO,
    max_picks: int = DEFAULT_MAX_PICKS,
) -> List[Mover]:
    movers = list(movers)
    excluded = {s.upper() for s in exclude}
    picked = []
    for mover in movers:
        if mover.symbol.upper() in excluded:
            continue
        size = abs(mover.change_pct)
        big_move = size >= min_move_pct
        volume_move = (
            mover.volume_ratio is not None
            and mover.volume_ratio >= min_volume_ratio
            and size >= min_move_pct / 2
        )
        if big_move or volume_move:
            picked.append(mover)
    picked.sort(key=lambda m: abs(m.change_pct), reverse=True)
    picked = picked[: max(0, max_picks)]
    # Fill the rest with the strongest uptrends, so each run covers the best chart candidates.
    taken = {m.symbol.upper() for m in picked}
    candidates = [
        m for m in movers
        if m.momentum is not None and m.symbol.upper() not in excluded | taken
    ]
    candidates.sort(key=lambda m: m.momentum, reverse=True)
    return picked + candidates[: max(0, max_picks - len(picked))]


def scan_universe(symbols: Sequence[str]) -> List[Mover]:
    """Download recent daily bars for all symbols in one request and measure moves."""
    import yfinance as yf

    data = yf.download(
        list(symbols),
        period="3mo",
        interval="1d",
        group_by="ticker",
        auto_adjust=False,
        progress=False,
        threads=True,
    )
    movers: List[Mover] = []
    for symbol in symbols:
        try:
            frame = data[symbol]
        except KeyError:
            continue
        frame = frame.dropna(subset=["Close"])
        measured = measure_move(list(frame["Close"]), list(frame["Volume"]))
        if measured is not None:
            movers.append(Mover(symbol, measured.change_pct, measured.volume_ratio,
                                momentum_score(list(frame["Close"]))))
    return movers


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Print DAX 40 / Nasdaq 100 movers and strongest uptrends as a stock list")
    parser.add_argument("--exclude", default="", help="Comma-separated symbols already analyzed")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(levelname)s %(message)s")
    universe = list(dict.fromkeys([*DAX40, *NASDAQ100]))
    try:
        movers = scan_universe(universe)
    except Exception as exc:  # the scan is optional; never block the main analysis
        logger.warning("Market scan failed: %s", exc)
        return 0

    picks = select_movers(
        movers,
        exclude=parse_symbols(args.exclude),
        min_move_pct=_env_float("SCANNER_MIN_MOVE_PCT", DEFAULT_MIN_MOVE_PCT),
        min_volume_ratio=_env_float("SCANNER_MIN_VOLUME_RATIO", DEFAULT_MIN_VOLUME_RATIO),
        max_picks=_env_int("SCANNER_MAX_PICKS", DEFAULT_MAX_PICKS),
    )
    logger.info("Market scan: %d of %d symbols measured, %d picked", len(movers), len(universe), len(picks))
    for mover in picks:
        ratio = f"{mover.volume_ratio:.1f}x" if mover.volume_ratio is not None else "n/a"
        logger.info("Market scan pick: %s change=%+.2f%% volume=%s", mover.symbol, mover.change_pct, ratio)
    print(",".join(m.symbol for m in picks))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
