"""Tests for the top-picks track record and holdings in the digest."""

from datetime import date, datetime
from types import SimpleNamespace

from src.services import track_record as tr
from src.services.top_picks import (
    format_top_picks_message,
    parse_holdings,
    select_holding_warnings,
)


def _r(code, score, price=100.0, decision="buy", action=None):
    r = SimpleNamespace(code=code, name=code, sentiment_score=score, current_price=price,
                        change_pct=1.0, decision_type=decision, action=action, success=True,
                        dashboard=None, buy_reason="", analysis_summary=f"{code} reason")
    r.get_core_conclusion = lambda: r.analysis_summary
    return r


def test_append_and_load_roundtrip(tmp_path):
    path = str(tmp_path / "sub" / "tr.csv")
    now = datetime(2026, 12, 10, 8, 30)
    assert tr.append(path, [_r("AAPL", 70, 200.0), _r("NOPRICE", 80, None)], now=now) == 1
    assert tr.append(path, [_r("SAP.DE", 66, 180.0)], now=now) == 1
    recs = tr.load(path)
    assert [(r.code, r.score, r.price, r.date) for r in recs] == [
        ("AAPL", 70, 200.0, "2026-12-10"), ("SAP.DE", 66, 180.0, "2026-12-10")]


def test_summary_counts_first_pick_per_ticker_and_skips_today():
    recs = [
        tr.PickRecord("2026-12-01", "08:30", "AAPL", 70, 100.0),
        tr.PickRecord("2026-12-02", "08:30", "AAPL", 72, 120.0),  # repeat: ignored
        tr.PickRecord("2026-12-03", "14:45", "MU", 75, 50.0),
        tr.PickRecord("2026-12-15", "08:30", "NVDA", 80, 10.0),   # today: ignored
        tr.PickRecord("2026-10-01", "08:30", "OLD", 80, 10.0),    # too old
    ]
    fetched = []

    def fetcher(codes):
        fetched.extend(codes)
        return {"MU": 45.0}

    line = tr.summary_line(recs, date(2026, 12, 15), known_prices={"AAPL": 110.0}, price_fetcher=fetcher)
    assert fetched == ["MU"]
    assert line == ("📈 Track record, last 30 days: 2 picks, 1 up, average +0.0% since picked. "
                    "Best AAPL +10.0%, worst MU -10.0%.")


def test_summary_empty_without_history():
    assert tr.summary_line([], date(2026, 12, 15), price_fetcher=lambda c: {}) == ""


def test_parse_holdings():
    assert parse_holdings(" sap.de@182.5 ; NVDA, , msft@abc\nRHM.DE@1500") == {
        "SAP.DE": 182.5, "NVDA": None, "MSFT": None, "RHM.DE": 1500.0}
    assert parse_holdings("") == {}


def test_holding_warnings_pick_weak_owned_stocks_only():
    holdings = {"SAP.DE": None, "NVDA": None, "AAPL": None}
    results = [_r("SAP.DE", 30, decision="hold"), _r("NVDA", 55, decision="sell"),
               _r("AAPL", 70), _r("MSFT", 10, decision="sell")]
    assert [r.code for r in select_holding_warnings(results, holdings, 40)] == ["SAP.DE", "NVDA"]


def test_message_marks_owned_picks_warnings_and_track_line():
    holdings = {"AAPL": 80.0, "SAP.DE": None}
    msg = format_top_picks_message(
        [_r("AAPL", 75)], 20, now=datetime(2026, 12, 16, 9, 30), holdings=holdings,
        warnings=[_r("SAP.DE", 30, decision="sell")], track_line="📈 Track record line.")
    assert "1. **AAPL** AAPL · score 75 · you own it" in msg
    assert "+25.0% since you bought" in msg
    assert "⚠️ **Your stocks looking weak**" in msg and "• **SAP.DE** SAP.DE · score 30" in msg
    assert "📈 Track record line." in msg


def test_message_only_warnings_and_only_track():
    msg = format_top_picks_message([], 20, now=datetime(2026, 12, 16, 9, 30),
                                   warnings=[_r("SAP.DE", 30, decision="sell")])
    assert msg.startswith("📭 No strong buy picks right now · Wed 16 Dec, 09:30")
    assert "SAP.DE" in msg
    msg2 = format_top_picks_message([], 20, now=datetime(2026, 12, 16, 9, 30), track_line="📈 T.")
    assert msg2 == "📭 No strong buy picks right now (20 stocks checked, Wed 16 Dec, 09:30).\n📈 T."
