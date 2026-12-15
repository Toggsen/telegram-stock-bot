"""Top picks digest: one short notification with only the strongest buy signals.

Enabled with ``TOP_PICKS_ONLY=true``. Instead of the full per-stock dashboard
and the market review, each run sends a single message listing the analysed
stocks whose signal is a buy and whose score is at least
``TOP_PICKS_MIN_SCORE``, best first, at most ``TOP_PICKS_MAX``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, List, Optional

from src.services.report_renderer import clean_sniper_value

_REASON_MAX_CHARS = 140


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


def _reason(result: Any) -> str:
    getter = getattr(result, "get_core_conclusion", None)
    text = getter() if callable(getter) else ""
    if not text:
        text = getattr(result, "buy_reason", "") or getattr(result, "analysis_summary", "")
    return _short(text, _REASON_MAX_CHARS)


def _pick_lines(rank: int, result: Any) -> List[str]:
    code = str(getattr(result, "code", "") or "")
    name = _short(getattr(result, "name", "") or code, 30)
    head = f"{rank}. **{code}** {name} · score {_score(result)}"
    details = []
    price = getattr(result, "current_price", None)
    if isinstance(price, (int, float)):
        details.append(f"{_currency(code)}{price:,.2f}")
    change = getattr(result, "change_pct", None)
    if isinstance(change, (int, float)):
        details.append(f"{change:+.1f}% today")
    target = _take_profit(result)
    if target:
        details.append(f"target {target}")
    lines = [head]
    if details:
        lines.append("   " + " · ".join(details))
    reason = _reason(result)
    if reason:
        lines.append(f"   {reason}")
    return lines


def format_top_picks_message(
    picks: List[Any],
    checked_count: int,
    now: Optional[datetime] = None,
) -> str:
    """Build the single Telegram message for a run."""
    stamp = (now or datetime.now()).strftime("%a %d %b, %H:%M")
    if not picks:
        return f"📭 No strong buy picks right now ({checked_count} stocks checked, {stamp})."
    lines = [f"🚀 **Top picks** · {stamp}", ""]
    for i, result in enumerate(picks, 1):
        lines.extend(_pick_lines(i, result))
        lines.append("")
    lines.append(f"{checked_count} stocks checked. Not financial advice.")
    return "\n".join(lines)
