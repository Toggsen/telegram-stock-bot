#!/usr/bin/env python3
"""Keep the bot on schedule when GitHub's cron does not fire (seen in this fork).

Runs inside .github/workflows/scheduler.yml for up to RUN_MINUTES, then starts
the next scheduler run itself (workflow_dispatch with GITHUB_TOKEN is allowed to
start workflows). While running it:
- answers Telegram chat messages every CHAT_INTERVAL seconds (python -m bot.telegram_poll)
- starts the daily analysis at the DAILY_SLOTS times (UTC, Monday to Friday),
  unless a run of it already started since that time.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from typing import Iterable, List, Optional, Tuple

import requests

logger = logging.getLogger("scheduler")

API = "https://api.github.com"
DAILY_WORKFLOW = "00-daily-analysis.yml"
SELF_WORKFLOW = "scheduler.yml"
DAILY_SLOTS = ((8, 30), (14, 45))  # UTC: 09:30 and 15:45 Berlin in winter
SLOT_GRACE = timedelta(minutes=45)


def due_slot(now: datetime, slots: Iterable[Tuple[int, int]] = DAILY_SLOTS,
             grace: timedelta = SLOT_GRACE) -> Optional[datetime]:
    """The weekday slot that is due now (started at most `grace` ago), or None."""
    if now.weekday() >= 5:
        return None
    for hour, minute in slots:
        slot = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if slot <= now < slot + grace:
            return slot
    return None


class GitHub:
    def __init__(self, repo: str, token: str, ref: str = "main"):
        self.repo, self.ref = repo, ref
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        })

    def runs_since(self, workflow: str, since: datetime) -> List[dict]:
        resp = self.session.get(
            f"{API}/repos/{self.repo}/actions/workflows/{workflow}/runs",
            params={"created": f">={since.strftime('%Y-%m-%dT%H:%M:%SZ')}", "per_page": 10},
            timeout=30,
        )
        resp.raise_for_status()
        return resp.json().get("workflow_runs", [])

    def dispatch(self, workflow: str, inputs: Optional[dict] = None) -> None:
        resp = self.session.post(
            f"{API}/repos/{self.repo}/actions/workflows/{workflow}/dispatches",
            json={"ref": self.ref, "inputs": inputs or {}},
            timeout=30,
        )
        resp.raise_for_status()


def poll_chat() -> None:
    if os.getenv("TELEGRAM_CHAT_ENABLED", "").lower() != "true":
        return
    try:
        subprocess.run([sys.executable, "-m", "bot.telegram_poll"], timeout=20 * 60, check=False)
    except subprocess.TimeoutExpired:
        logger.warning("Chat poll timed out")


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(levelname)s | %(message)s")
    gh = GitHub(os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_TOKEN"],
                os.getenv("GITHUB_REF_NAME", "main"))
    run_minutes = int(os.getenv("RUN_MINUTES", "330"))
    chat_interval = int(os.getenv("CHAT_INTERVAL", "60"))
    deadline = time.monotonic() + run_minutes * 60
    started_slots = set()

    while time.monotonic() < deadline:
        now = datetime.now(timezone.utc)
        slot = due_slot(now)
        if slot is not None and slot not in started_slots:
            started_slots.add(slot)
            try:
                if gh.runs_since(DAILY_WORKFLOW, slot):
                    logger.info("Daily analysis already started for slot %s", slot.isoformat())
                else:
                    gh.dispatch(DAILY_WORKFLOW, {"mode": "full", "force_run": "false"})
                    logger.info("Started daily analysis for slot %s", slot.isoformat())
            except Exception as exc:
                started_slots.discard(slot)
                logger.error("Could not start daily analysis: %s", exc)
        poll_chat()
        time.sleep(max(5, chat_interval))

    for attempt in range(5):
        try:
            gh.dispatch(SELF_WORKFLOW)
            logger.info("Started the next scheduler run")
            return 0
        except Exception as exc:
            logger.error("Could not start the next scheduler run (attempt %d): %s", attempt + 1, exc)
            time.sleep(30)
    return 1


if __name__ == "__main__":
    sys.exit(main())
