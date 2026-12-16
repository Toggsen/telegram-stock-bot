"""Top picks digest: one short notification with only the strongest buy signals.

Enabled with ``TOP_PICKS_ONLY=true``. Instead of the full per-stock dashboard
and the market review, each run sends a single message listing the analysed
stocks whose signal is a buy and whose score is at least
``TOP_PICKS_MIN_SCORE``, best first, at most ``TOP_PICKS_MAX``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional

from src.services.report_renderer import clean_sniper_value

_REASON_MAX_CHARS = 140
# Shorter reasons when many picks, so the message stays one Telegram message.
_REASON_MAX_CHARS_MANY = 80
_MANY_PICKS = 6


def _is_buy(result: Any) -> bool:
    decision = str(getattr(result, "decision_type", "") or "").strip().lower()
    action = str(getattr(result, "action", "") or "").strip().lower()
    return decision == "buy" or action in {"buy", "add"}


def _score(result: Any) -> int:
    try:
        return int(getattr(result, "sentiment_score", 0) or 0)
    except (TypeError, ValueError):
        return 0


def select_top_picks(results: Iterable[Any], min_score: int, max_picks: int) -> List[Any]:
    """Return successful buy-signal results with score >= min_score, best first."""
    picks = [
        r for r in results
        if getattr(r, "success", True) and _is_buy(r) and _score(r) >= min_score
    ]
    picks.sort(key=_score, reverse=True)
    return picks[: max(0, max_picks)]


def parse_holdings(raw: Optional[str]) -> Dict[str, Optional[float]]:
    """Parse HOLDINGS like ``SAP.DE@182.5, NVDA`` into {ticker: buy price or None}."""
    holdings: Dict[str, Optional[float]] = {}
    for part in str(raw or "").replace(";", ",").replace("\n", ",").split(","):
        token = part.strip()
        if not token:
            continue
        code, _, price = token.partition("@")
        code = code.strip().upper()
        if not code:
            continue
        try:
            holdings[code] = float(price) if price.strip() else None
        except ValueError:
            holdings[code] = None
    return holdings


def select_holding_warnings(results: Iterable[Any], holdings: Dict[str, Optional[float]],
                            warn_score: int) -> List[Any]:
    """Held stocks that look weak: a sell/reduce signal or a score below warn_score."""
    weak = []
    for r in results:
        if not getattr(r, "success", True) or str(getattr(r, "code", "")).upper() not in holdings:
            continue
        decision = str(getattr(r, "decision_type", "") or "").lower()
        action = str(getattr(r, "action", "") or "").lower()
        if decision == "sell" or action in {"sell", "reduce", "avoid"} or _score(r) < warn_score:
            weak.append(r)
    weak.sort(key=_score)
    return weak


def _currency(code: str) -> str:
    return "€" if str(code).upper().endswith(".DE") else "$"


def _short(text: Any, limit: int) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def _take_profit(result: Any) -> str:
    dashboard = getattr(result, "dashboard", None)
    if not isinstance(dashboard, dict):
        return ""
    battle = dashboard.get("battle_plan")
    sniper = battle.get("sniper_points") if isinstance(battle, dict) else None
    if not isinstance(sniper, dict):
        return ""
    value = clean_sniper_value(sniper.get("take_profit"))
    return "" if value == "N/A" else _short(value, 20)


def _reason(result: Any, limit: int = _REASON_MAX_CHARS) -> str:
    getter = getattr(result, "get_core_conclusion", None)
    text = getter() if callable(getter) else ""
    if not text:
        text = getattr(result, "buy_reason", "") or getattr(result, "analysis_summary", "")
    return _short(text, limit)


def _pick_lines(rank: Optional[int], result: Any, holdings: Optional[Dict[str, Optional[float]]] = None,
                reason_limit: int = _REASON_MAX_CHARS) -> List[str]:
    code = str(getattr(result, "code", "") or "")
    name = _short(getattr(result, "name", "") or code, 30)
    prefix = f"{rank}. " if rank is not None else "• "
    head = f"{prefix}**{code}** {name} · score {_score(result)}"
    holdings = holdings or {}
    owned = code.upper() in holdings
    if owned and rank is not None:
        head += " · you own it"
    details = []
    price = getattr(result, "current_price", None)
    if isinstance(price, (int, float)):
        details.append(f"{_currency(code)}{price:,.2f}")
    change = getattr(result, "change_pct", None)
    if isinstance(change, (int, float)):
        details.append(f"{change:+.1f}% today")
    buy_price = holdings.get(code.upper()) if owned else None
    if buy_price and isinstance(price, (int, float)):
        details.append(f"{(price / buy_price - 1) * 100:+.1f}% since you bought")
    target = _take_profit(result) if rank is not None else ""
    if target:
        details.append(f"target {target}")
    lines = [head]
    if details:
        lines.append("   " + " · ".join(details))
    reason = _reason(result, reason_limit)
    if reason:
        lines.append(f"   {reason}")
    return lines


def format_top_picks_message(
    picks: List[Any],
    checked_count: int,
    now: Optional[datetime] = None,
    holdings: Optional[Dict[str, Optional[float]]] = None,
    warnings: Optional[List[Any]] = None,
    track_line: str = "",
) -> str:
    """Build the single Telegram message for a run."""
    stamp = (now or datetime.now()).strftime("%a %d %b, %H:%M")
    warnings = warnings or []
    if not picks and not warnings:
        line = f"📭 No strong buy picks right now ({checked_count} stocks checked, {stamp})."
        return f"{line}\n{track_line}" if track_line else line
    lines: List[str] = []
    reason_limit = _REASON_MAX_CHARS_MANY if len(picks) + len(warnings) >= _MANY_PICKS else _REASON_MAX_CHARS
    if picks:
        lines += [f"🚀 **Top picks** · {stamp}", ""]
        for i, result in enumerate(picks, 1):
            lines.extend(_pick_lines(i, result, holdings, reason_limit))
            lines.append("")
    else:
        lines += [f"📭 No strong buy picks right now · {stamp}", ""]
    if warnings:
        lines += ["⚠️ **Your stocks looking weak**"]
        for result in warnings:
            lines.extend(_pick_lines(None, result, holdings, reason_limit))
        lines.append("")
    if track_line:
        lines += [track_line, ""]
    lines.append(f"{checked_count} stocks checked. Not financial advice.")
    return "\n".join(lines)
