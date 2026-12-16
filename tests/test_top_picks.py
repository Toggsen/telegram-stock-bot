"""Tests for the TOP_PICKS_ONLY digest (one short message with strong buy signals)."""

from datetime import datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

from src.services.top_picks import format_top_picks_message, select_top_picks


def _result(code, score, decision="buy", success=True, **extra):
    base = dict(
        code=code,
        name=f"{code} Corp",
        sentiment_score=score,
        decision_type=decision,
        action=None,
        success=success,
        current_price=100.0,
        change_pct=2.5,
        dashboard={
            "core_conclusion": {"one_sentence": f"{code} breaks out on volume"},
            "battle_plan": {"sniper_points": {"take_profit": "120.00"}},
        },
        buy_reason="",
        analysis_summary="",
    )
    base.update(extra)
    r = SimpleNamespace(**base)
    r.get_core_conclusion = lambda: r.dashboard["core_conclusion"]["one_sentence"]
    return r


def test_select_keeps_only_strong_buys_best_first():
    results = [
        _result("AAPL", 70),
        _result("MSFT", 90),
        _result("NVDA", 80, decision="hold"),
        _result("SAP.DE", 60),
        _result("TSLA", 95, success=False),
    ]
    picks = select_top_picks(results, min_score=65, max_picks=5)
    assert [p.code for p in picks] == ["MSFT", "AAPL"]


def test_select_respects_max_picks_and_add_action():
    results = [_result(f"S{i}", 70 + i, decision="hold", action="add") for i in range(8)]
    picks = select_top_picks(results, min_score=65, max_picks=3)
    assert [p.code for p in picks] == ["S7", "S6", "S5"]


def test_message_lists_picks_with_price_target_and_reason():
    now = datetime(2026, 12, 15, 9, 30)
    msg = format_top_picks_message([_result("SAP.DE", 78), _result("NVDA", 72)], 19, now=now)
    assert msg.startswith("🚀 **Top picks** · Tue 15 Dec, 09:30")
    assert "1. **SAP.DE** SAP.DE Corp · score 78" in msg
    assert "€100.00 · +2.5% today · target 120.00" in msg
    assert "$100.00" in msg
    assert "NVDA breaks out on volume" in msg
    assert msg.rstrip().endswith("19 stocks checked. Not financial advice.")
    assert len(msg) < 4096


def test_message_when_nothing_qualifies_is_one_line():
    msg = format_top_picks_message([], 19, now=datetime(2026, 12, 15, 15, 45))
    assert msg == "📭 No strong buy picks right now (19 stocks checked, Tue 15 Dec, 15:45)."


def test_pipeline_sends_single_digest_message():
    from src.core.pipeline import StockAnalysisPipeline

    pipeline = StockAnalysisPipeline.__new__(StockAnalysisPipeline)
    pipeline.config = SimpleNamespace(top_picks_only=True, top_picks_min_score=65, top_picks_max=5)
    pipeline.notifier = MagicMock()
    pipeline.notifier.is_available.return_value = True
    pipeline.notifier.send.return_value = True

    pipeline._send_top_picks([_result("AAPL", 80), _result("MSFT", 40)], checked_count=2)

    pipeline.notifier.send.assert_called_once()
    sent = pipeline.notifier.send.call_args.args[0]
    assert "AAPL" in sent and "MSFT" not in sent


def test_config_top_picks_turns_off_market_review_and_single_notify(monkeypatch):
    from src.config import Config

    monkeypatch.setenv("TOP_PICKS_ONLY", "true")
    monkeypatch.setenv("MARKET_REVIEW_ENABLED", "true")
    monkeypatch.setenv("SINGLE_STOCK_NOTIFY", "true")
    monkeypatch.setenv("TOP_PICKS_MIN_SCORE", "70")
    Config.reset_instance()
    try:
        cfg = Config.get_instance()
        assert cfg.top_picks_only is True
        assert cfg.market_review_enabled is False
        assert cfg.single_stock_notify is False
        assert cfg.top_picks_min_score == 70
        assert cfg.top_picks_max == 5
    finally:
        Config.reset_instance()


def test_fifteen_picks_fit_in_one_telegram_message():
    long_reason = "Strong momentum above rising averages with good news flow " * 5
    picks = []
    for i in range(15):
        r = _result(f"T{i:02d}.DE", 90 - i, name="A fairly long company name AG")
        r.dashboard["core_conclusion"]["one_sentence"] = long_reason
        picks.append(r)
    text = format_top_picks_message(picks, 140, datetime(2026, 12, 16, 9, 30),
                                    track_line="Track record, last 30 days: 10 picks.")
    assert "15. **T14.DE**" in text
    assert len(text) < 4000
