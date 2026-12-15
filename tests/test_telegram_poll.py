"""Tests for the polling Telegram chat (bot/telegram_poll.py)."""

from datetime import datetime
from unittest.mock import MagicMock, patch

from bot import telegram_poll as tp


def _update(uid, chat_id, text):
    return {"update_id": uid, "message": {"chat": {"id": chat_id}, "text": text}}


def _poller(updates):
    p = tp.TelegramPoller("TOKEN", "42", session=MagicMock())
    calls = []

    def fake_call(method, **params):
        calls.append((method, params))
        if method == "getUpdates":
            return [] if "offset" in params else updates
        return True

    p._call = fake_call
    return p, calls


def test_only_owner_messages_are_answered_and_updates_confirmed_first():
    updates = [_update(11, 42, "/help"), _update(10, 999, "hack me"), _update(12, 42, "  ")]
    p, calls = _poller(updates)
    assert p.run_once() == 1
    methods = [m for m, _ in calls]
    assert methods[:2] == ["getUpdates", "getUpdates"]
    assert calls[1][1]["offset"] == 13
    sent = [params for m, params in calls if m == "sendMessage"]
    assert len(sent) == 1 and sent[0]["chat_id"] == "42" and "/analyze" in sent[0]["text"]


def test_no_updates_sends_nothing():
    p, calls = _poller([])
    assert p.run_once() == 0
    assert [m for m, _ in calls] == ["getUpdates"]


def test_question_goes_to_ai_with_ticker_context():
    p, calls = _poller([_update(1, 42, "How does NVDA look vs SAP.DE?")])
    with patch.object(tp, "describe_ticker", side_effect=lambda t: f"{t}: data") as desc, \
         patch("src.analyzer.GeminiAnalyzer") as analyzer:
        analyzer.return_value.generate_text.return_value = "Looks strong. Not financial advice."
        p.run_once()
    assert [c.args[0] for c in desc.call_args_list] == ["NVDA", "SAP.DE"]
    prompt = analyzer.return_value.generate_text.call_args.args[0]
    assert "NVDA: data" in prompt and "SAP.DE: data" in prompt and "How does NVDA look" in prompt
    sent = [params["text"] for m, params in calls if m == "sendMessage"]
    assert sent == ["Looks strong. Not financial advice."]


def test_analyze_command_runs_single_stock_analysis():
    p, calls = _poller([_update(1, 42, "/analyze sap.de")])
    with patch.object(tp, "run_full_analysis", return_value=True) as run:
        p.run_once()
    run.assert_called_once_with("SAP.DE")
    sent = [params["text"] for m, params in calls if m == "sendMessage"]
    assert sent == ["Analyzing SAP.DE, the report follows in 1-3 minutes."]


def test_failed_answer_sends_apology_and_keeps_going():
    p, calls = _poller([_update(1, 42, "what about AAPL"), _update(2, 42, "/help")])
    with patch.object(tp, "answer_question", side_effect=RuntimeError("llm down")):
        assert p.run_once() == 1
    sent = [params["text"] for m, params in calls if m == "sendMessage"]
    assert sent[0].startswith("Sorry, something went wrong")
    assert "/analyze" in sent[1]


def test_extract_tickers_skips_common_words_and_caps_count():
    assert tp.extract_tickers("Should I BUY $NVDA or SAP.DE or AAPL or MSFT today?") == ["NVDA", "SAP.DE", "AAPL"]
    assert tp.extract_tickers("what do you think about the market") == []


def test_chunks_split_long_text():
    text = ("x" * 3000 + "\n") * 3
    parts = tp._chunks(text, 4000)
    assert len(parts) == 3 and all(len(p) <= 4000 for p in parts)


def test_prompt_mentions_rules_and_missing_data():
    prompt = tp.build_prompt("hi", [], datetime(2026, 12, 15, 9, 0))
    assert "Not financial advice" in prompt and "no ticker data" in prompt


def test_portfolio_question_adds_holdings_context(monkeypatch):
    monkeypatch.setenv("HOLDINGS", "SAP.DE@180,NVDA")
    with patch.object(tp, "describe_ticker", side_effect=lambda t: f"{t}: data") as desc, \
         patch("src.analyzer.GeminiAnalyzer") as analyzer:
        analyzer.return_value.generate_text.return_value = "ok"
        tp.answer_question("how are my stocks doing?")
    assert [c.args[0] for c in desc.call_args_list] == ["SAP.DE", "NVDA"]
    assert "Stocks the user owns: SAP.DE, NVDA" in analyzer.return_value.generate_text.call_args.args[0]
