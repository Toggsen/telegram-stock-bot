# -*- coding: utf-8 -*-
"""Telegram chat via polling (no server needed).

Run every few minutes (GitHub Actions cron): ``python -m bot.telegram_poll``.

It reads new messages with the Bot API ``getUpdates`` call, answers only the
owner chat (``TELEGRAM_CHAT_ID``) and ignores everyone else. Telegram keeps the
read position itself: once updates are confirmed with ``offset`` they are not
returned again, so no state is stored between runs.

Messages:
- ``/help`` or ``/start``: short help
- ``/analyze TICKER``: full analysis of one stock (runs ``main.py``; the report
  arrives as separate messages)
- anything else: a question for the AI, answered with live price data and
  recent Yahoo Finance headlines for the tickers it mentions
"""

from __future__ import annotations

import logging
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional

import requests

logger = logging.getLogger(__name__)

API_BASE = "https://api.telegram.org"
REQUEST_TIMEOUT = 20
MAX_TICKERS = 3
MAX_MESSAGE_CHARS = 4000
ANALYZE_TIMEOUT_SECONDS = 15 * 60

HELP_TEXT = (
    "Hi! Ask me anything about stocks, for example:\n"
    "• How does NVDA look for the next few days?\n"
    "• Compare SAP.DE and MSFT\n"
    "• Why is RHM.DE down today?\n\n"
    "Commands:\n"
    "/analyze TICKER: full analysis of one stock (takes 1-3 minutes)\n"
    "/help: this message\n\n"
    "German stocks end in .DE (SAP.DE). I check for new messages every few "
    "minutes, so replies are not instant. Not financial advice."
)

_TICKER_RE = re.compile(r"\$?\b([A-Z]{1,5}(?:\.[A-Z]{1,2})?)\b")
_STOPWORDS = {
    "A", "I", "AI", "AND", "OR", "THE", "IS", "IT", "TO", "IN", "ON", "OF", "FOR",
    "BUY", "SELL", "HOLD", "US", "USA", "EU", "DE", "DAX", "ETF", "CEO", "IPO",
    "EPS", "PE", "OK", "YES", "NO", "NOW", "TODAY", "MY", "ME", "DO", "BE", "AT",
    "AM", "PM", "UTC", "CET", "EUR", "USD", "GDP", "FED", "ECB", "Q", "TR",
}


class TelegramPoller:
    """Read new messages, answer the owner, confirm the updates."""

    def __init__(self, token: str, owner_chat_id: str, session: Optional[requests.Session] = None):
        self.token = token
        self.owner_chat_id = str(owner_chat_id).strip()
        self.session = session or requests.Session()

    # --- Bot API -----------------------------------------------------------
    def _call(self, method: str, **params: Any) -> Any:
        resp = self.session.post(
            f"{API_BASE}/bot{self.token}/{method}",
            json=params,
            timeout=REQUEST_TIMEOUT,
        )
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"Telegram {method} failed: {data.get('description')}")
        return data.get("result")

    def get_updates(self, offset: Optional[int] = None) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"timeout": 0, "allowed_updates": ["message"]}
        if offset is not None:
            params["offset"] = offset
        return self._call("getUpdates", **params) or []

    def send(self, text: str) -> None:
        for chunk in _chunks(text, MAX_MESSAGE_CHARS):
            self._call("sendMessage", chat_id=self.owner_chat_id, text=chunk,
                       disable_web_page_preview=True)

    def typing(self) -> None:
        try:
            self._call("sendChatAction", chat_id=self.owner_chat_id, action="typing")
        except Exception:
            pass

    # --- Main loop ---------------------------------------------------------
    def run_once(self) -> int:
        """Handle all pending messages once. Returns how many were answered."""
        updates = self.get_updates()
        if not updates:
            logger.info("No new Telegram messages")
            return 0
        # Confirm first, so a crash while answering never repeats a message forever.
        last_id = max(int(u.get("update_id", 0)) for u in updates)
        self.get_updates(offset=last_id + 1)

        answered = 0
        for text in owner_messages(updates, self.owner_chat_id):
            try:
                self.handle(text)
                answered += 1
            except Exception as exc:
                logger.exception("Failed to answer Telegram message: %s", exc)
                try:
                    self.send("Sorry, something went wrong while answering. Please try again later.")
                except Exception:
                    pass
        logger.info("Telegram poll: %d update(s), %d answered", len(updates), answered)
        return answered

    def handle(self, text: str) -> None:
        stripped = text.strip()
        command, _, rest = stripped.partition(" ")
        command = command.split("@", 1)[0].lower()
        if command in ("/start", "/help"):
            self.send(HELP_TEXT)
            return
        if command == "/analyze":
            ticker = rest.strip().upper()
            if not ticker:
                self.send("Usage: /analyze TICKER, for example /analyze SAP.DE")
                return
            self.send(f"Analyzing {ticker}, the report follows in 1-3 minutes.")
            if not run_full_analysis(ticker):
                self.send(f"Sorry, the analysis of {ticker} failed. Check the ticker and try again.")
            return
        if stripped.startswith("/"):
            self.send("Unknown command. Send /help to see what I can do.")
            return
        self.typing()
        self.send(answer_question(stripped))


def owner_messages(updates: Iterable[Dict[str, Any]], owner_chat_id: str) -> List[str]:
    """Texts sent by the owner chat, oldest first; everything else is ignored."""
    texts = []
    for update in sorted(updates, key=lambda u: int(u.get("update_id", 0))):
        message = update.get("message") or {}
        chat_id = str((message.get("chat") or {}).get("id", ""))
        text = message.get("text")
        if chat_id != str(owner_chat_id) or not isinstance(text, str) or not text.strip():
            if chat_id and chat_id != str(owner_chat_id):
                logger.warning("Ignoring Telegram message from a chat that is not the owner")
            continue
        texts.append(text)
    return texts


def extract_tickers(text: str) -> List[str]:
    """Upper-case ticker-like words (AAPL, SAP.DE, $NVDA), at most MAX_TICKERS."""
    found: List[str] = []
    for match in _TICKER_RE.finditer(text):
        token = match.group(1)
        if token in _STOPWORDS or token in found:
            continue
        found.append(token)
        if len(found) >= MAX_TICKERS:
            break
    return found


def _chunks(text: str, size: int) -> List[str]:
    text = text or ""
    if len(text) <= size:
        return [text] if text else []
    parts, current = [], ""
    for line in text.splitlines(keepends=True):
        if len(current) + len(line) > size and current:
            parts.append(current)
            current = ""
        while len(line) > size:
            parts.append(line[:size])
            line = line[size:]
        current += line
    if current:
        parts.append(current)
    return parts


def describe_ticker(ticker: str) -> Optional[str]:
    """Short price summary and recent headlines for one ticker, or None if unknown."""
    import yfinance as yf

    try:
        hist = yf.Ticker(ticker).history(period="3mo", interval="1d", auto_adjust=False)
    except Exception as exc:
        logger.info("No price data for %s: %s", ticker, exc)
        return None
    if hist is None or hist.empty or "Close" not in hist:
        return None
    closes = hist["Close"].dropna()
    if len(closes) < 2:
        return None
    last = float(closes.iloc[-1])

    def change(days: int) -> str:
        if len(closes) <= days:
            return "n/a"
        base = float(closes.iloc[-1 - days])
        return f"{(last / base - 1) * 100:+.1f}%" if base else "n/a"

    ma20 = float(closes.tail(20).mean())
    lines = [
        f"{ticker}: last close {last:.2f} ({closes.index[-1].date()}), "
        f"1 day {change(1)}, 5 days {change(5)}, 1 month {change(21)}, "
        f"3-month range {float(closes.min()):.2f}-{float(closes.max()):.2f}, "
        f"20-day average {ma20:.2f}"
    ]
    try:
        from src.search_service import YahooNewsSearchProvider

        news = YahooNewsSearchProvider().search(ticker, max_results=4, days=7)
        for item in news.results if news.success else []:
            date = f"{item.published_date} " if item.published_date else ""
            lines.append(f"  news {date}{item.source}: {item.title}")
    except Exception as exc:
        logger.info("No news for %s: %s", ticker, exc)
    return "\n".join(lines)


_PORTFOLIO_WORDS = ("my stock", "my share", "portfolio", "holding", "i own", "i hold", "my position")


def build_prompt(question: str, context_blocks: List[str], now: datetime,
                 holdings: Optional[List[str]] = None) -> str:
    context = "\n".join(context_blocks) if context_blocks else "(no ticker data found in the question)"
    owned = ", ".join(holdings) if holdings else "not given"
    return (
        "You are a concise stock assistant in a Telegram chat. The user trades US and "
        "German stocks on Trade Republic and focuses on short-term trades (days to weeks). "
        "Answer in English, in plain text without tables or markdown headings, at most "
        "about 150 words. Use the live data below when it is relevant, say when data is "
        "missing, and do not invent numbers. If the user asks whether to buy or sell, give "
        "a clear view with the main reason and the main risk. End with 'Not financial advice.'\n\n"
        f"Current time (UTC): {now:%Y-%m-%d %H:%M}\n"
        f"Stocks the user owns: {owned}\n"
        f"Live data:\n{context}\n\n"
        f"User question: {question}"
    )


def answer_question(question: str) -> str:
    from src.services.top_picks import parse_holdings

    holdings = list(parse_holdings(os.getenv("HOLDINGS", "")))
    tickers = extract_tickers(question)
    if holdings and any(w in question.lower() for w in _PORTFOLIO_WORDS):
        tickers += [h for h in holdings if h not in tickers][:5]
    blocks = [b for b in (describe_ticker(t) for t in tickers) if b]
    prompt = build_prompt(question, blocks, datetime.now(timezone.utc), holdings)
    from src.analyzer import GeminiAnalyzer

    reply = GeminiAnalyzer().generate_text(prompt, max_tokens=800, temperature=0.4)
    if not reply or not reply.strip():
        return "Sorry, the AI did not answer this time. Please try again in a few minutes."
    return reply.strip()


def run_full_analysis(ticker: str) -> bool:
    """Run the normal single-stock analysis; the report is pushed by main.py itself."""
    env = dict(os.environ)
    env.update({"TOP_PICKS_ONLY": "false", "MARKET_REVIEW_ENABLED": "false", "SINGLE_STOCK_NOTIFY": "false"})
    cmd = [sys.executable, "main.py", "--stocks", ticker, "--no-market-review", "--force-run"]
    try:
        result = subprocess.run(cmd, env=env, timeout=ANALYZE_TIMEOUT_SECONDS, check=False)
    except subprocess.TimeoutExpired:
        logger.error("Single-stock analysis timed out for %s", ticker)
        return False
    return result.returncode == 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.getenv("TELEGRAM_CHAT_ID", "").strip()
    if not token or not chat_id:
        logger.error("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required")
        return 1
    TelegramPoller(token, chat_id).run_once()
    return 0


if __name__ == "__main__":
    sys.exit(main())
