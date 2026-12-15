"""Tests for scripts/actions_scheduler.py (cron replacement)."""

import importlib.util
from datetime import datetime, timezone
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "actions_scheduler", Path(__file__).resolve().parents[1] / "scripts" / "actions_scheduler.py")
sched = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sched)


def _at(day, hour, minute):
    return datetime(2026, 12, day, hour, minute, tzinfo=timezone.utc)


def test_due_slot_on_weekdays_within_grace():
    assert sched.due_slot(_at(16, 8, 30)) == _at(16, 8, 30)   # Wednesday
    assert sched.due_slot(_at(16, 9, 10)) == _at(16, 8, 30)
    assert sched.due_slot(_at(16, 9, 16)) is None
    assert sched.due_slot(_at(16, 8, 29)) is None
    assert sched.due_slot(_at(16, 14, 50)) == _at(16, 14, 45)


def test_no_slot_on_weekend():
    assert sched.due_slot(_at(19, 8, 35)) is None  # Saturday
