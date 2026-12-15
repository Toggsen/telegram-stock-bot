"""Market scanner selection rules (offline)."""
import math

from src.services.market_scanner import (
    DAX40,
    NASDAQ100,
    Mover,
    measure_move,
    parse_symbols,
    select_movers,
)
from src.services.market_symbol_utils import get_suffix_market


def test_universe_sizes_and_markets():
    assert len(DAX40) == 40
    assert all(get_suffix_market(s) == "de" for s in DAX40)
    assert len(set(NASDAQ100)) == len(NASDAQ100)


def test_measure_move_uses_last_two_closes_and_20_day_volume():
    closes = [100.0] * 21 + [110.0]
    volumes = [1000.0] * 21 + [3000.0]
    mover = measure_move(closes, volumes)
    assert math.isclose(mover.change_pct, 10.0)
    assert math.isclose(mover.volume_ratio, 3.0)


def test_measure_move_skips_missing_data():
    assert measure_move([100.0], [1.0]) is None
    assert measure_move([float("nan"), 100.0], [1.0, 1.0]) is None


def test_select_movers_rules_ranking_cap_and_exclude():
    movers = [
        Mover("AAA", 5.0, 1.0),     # big move
        Mover("BBB", -7.0, None),   # big drop, no volume data
        Mover("CCC", 2.5, 3.0),     # medium move with volume spike
        Mover("DDD", 2.5, 1.2),     # medium move, normal volume -> skip
        Mover("EEE", 1.0, 5.0),     # volume spike, tiny move -> skip
        Mover("SAP.DE", 9.0, 2.0),  # already in watchlist -> skip
    ]
    picked = select_movers(movers, exclude=["sap.de"], max_picks=5)
    assert [m.symbol for m in picked] == ["BBB", "AAA", "CCC"]
    assert [m.symbol for m in select_movers(movers, max_picks=1)] == ["SAP.DE"]


def test_parse_symbols():
    assert parse_symbols(" aapl, SAP.DE ,,") == ["AAPL", "SAP.DE"]


def test_scan_universe_reads_grouped_yfinance_frame(monkeypatch):
    import sys
    import types

    import numpy as np
    import pandas as pd

    from src.services import market_scanner

    idx = pd.date_range("2026-11-01", periods=22, freq="B")
    columns = pd.MultiIndex.from_product([["SAP.DE", "AAPL"], ["Close", "Volume"]])
    frame = pd.DataFrame(index=idx, columns=columns, dtype=float)
    frame[("SAP.DE", "Close")] = [100.0] * 21 + [95.0]
    frame[("SAP.DE", "Volume")] = [10.0] * 22
    frame[("AAPL", "Close")] = np.nan  # Yahoo returned nothing
    frame[("AAPL", "Volume")] = np.nan

    fake = types.SimpleNamespace(download=lambda *a, **k: frame)
    monkeypatch.setitem(sys.modules, "yfinance", fake)
    movers = market_scanner.scan_universe(["SAP.DE", "AAPL", "MISSING"])
    assert [m.symbol for m in movers] == ["SAP.DE"]
    assert math.isclose(movers[0].change_pct, -5.0)


def test_momentum_score_rewards_uptrend():
    from src.services.market_scanner import momentum_score

    up = [100 + i for i in range(60)]
    down = [160 - i for i in range(60)]
    assert momentum_score(up) > momentum_score(down)
    assert momentum_score(up[:10]) is None


def test_select_fills_with_strongest_uptrends_after_movers():
    from src.services.market_scanner import Mover, select_movers

    movers = [
        Mover("BIG", 6.0, 1.0, 1.0),
        Mover("M1", 0.5, 1.0, 9.0),
        Mover("M2", 0.2, 1.0, 5.0),
        Mover("WATCH", 0.1, 1.0, 20.0),
        Mover("NOHIST", 0.1, 1.0, None),
    ]
    picks = select_movers(movers, exclude=["watch"], max_picks=3)
    assert [m.symbol for m in picks] == ["BIG", "M1", "M2"]
