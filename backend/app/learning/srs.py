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


# ---- FSRS (py-fsrs, MIT) with the SM-2 above kept as the automatic fallback -------------------
try:
    from fsrs import Card as _FCard, Rating as _FRating, Scheduler as _FScheduler, State as _FState
    _SCHED = _FScheduler(enable_fuzzing=False)
    FSRS_OK = True
except Exception:                                                     # library missing or broken: SM-2 keeps working
    FSRS_OK = False
_RATING = {0: "Again", 1: "Hard", 2: "Good", 3: "Easy"}


def _bootstrap(ease: float, interval_days: int, reps: int, now: datetime):
    """A card reviewed before FSRS existed: start FSRS from what SM-2 knew."""
    d = min(10.0, max(1.0, 1 + (3.0 - ease) / 1.7 * 9))
    return dict(state=2, step=None, stability=float(max(interval_days, 1)), difficulty=d, last_review=now - timedelta(days=max(interval_days, 1)))


def review(card: dict, grade: int, now: datetime | None = None) -> dict:
    """card: ease, interval_days, reps, due_at, fsrs_state, fsrs_step, stability, difficulty, last_review_at.
    Returns the new values (same keys plus the legacy ease/interval_days/reps kept in step, for display and fallback)."""
    if grade not in QUALITY:
        raise ValueError("bad_grade")
    now = now or datetime.now(timezone.utc)
    legacy = next_state(card["ease"], card["interval_days"], card["reps"], grade, now)
    out = dict(ease=legacy[0], interval_days=legacy[1], reps=legacy[2], due_at=legacy[3], algo="sm2",
               fsrs_state=card.get("fsrs_state"), fsrs_step=card.get("fsrs_step"), stability=card.get("stability"), difficulty=card.get("difficulty"))
    if not FSRS_OK:
        return out
    try:
        st = card.get("fsrs_state")
        if st is None and card["reps"] > 0:
            b = _bootstrap(card["ease"], card["interval_days"], card["reps"], now)
            c = _FCard(state=_FState(b["state"]), step=b["step"], stability=b["stability"], difficulty=b["difficulty"], due=card["due_at"], last_review=b["last_review"])
        elif st is None:
            c = _FCard(due=now)
        else:
            c = _FCard(state=_FState(st), step=card.get("fsrs_step"), stability=card.get("stability"), difficulty=card.get("difficulty"),
                       due=card["due_at"], last_review=card.get("last_review_at"))
        c2, _ = _SCHED.review_card(c, getattr(_FRating, _RATING[grade]), now)
        due = c2.due if c2.due.tzinfo else c2.due.replace(tzinfo=timezone.utc)
        days = max(0, round((due - now).total_seconds() / 86400))
        out.update(due_at=due, interval_days=days, algo="fsrs", fsrs_state=int(c2.state), fsrs_step=c2.step, stability=c2.stability, difficulty=c2.difficulty,
                   reps=0 if grade == 0 else card["reps"] + 1)
    except Exception:                                                 # never lose a review: fall back to the SM-2 result
        pass
    return out
