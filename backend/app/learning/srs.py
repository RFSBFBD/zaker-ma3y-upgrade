"""Spaced repetition for flashcards: the SM-2 algorithm (SuperMemo 2), deterministic, no AI.
grade: 0 again, 1 hard, 2 good, 3 easy (mapped to SM-2 quality 1, 3, 4, 5)."""
from __future__ import annotations
from datetime import datetime, timedelta, timezone

QUALITY = {0: 1, 1: 3, 2: 4, 3: 5}
MIN_EASE = 1.3


def next_state(ease: float, interval_days: int, reps: int, grade: int, now: datetime | None = None) -> tuple[float, int, int, datetime]:
    if grade not in QUALITY:
        raise ValueError("bad_grade")
    q, now = QUALITY[grade], now or datetime.now(timezone.utc)
    if q < 3:                                   # forgotten: start again, due in 10 minutes (same session), ease drops
        return max(MIN_EASE, ease - 0.2), 0, 0, now + timedelta(minutes=10)
    ease = max(MIN_EASE, ease + 0.1 - (5 - q) * (0.08 + (5 - q) * 0.02))
    reps += 1
    if reps == 1:
        interval = 1
    elif reps == 2:
        interval = 6
    else:
        interval = max(interval_days + 1, round(interval_days * ease * (0.85 if grade == 1 else 1.3 if grade == 3 else 1.0)))
    return ease, interval, reps, now + timedelta(days=interval)
