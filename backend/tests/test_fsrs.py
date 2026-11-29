from __future__ import annotations
from datetime import datetime, timedelta, timezone
import pytest
from app.learning import srs

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
NEW = dict(ease=2.5, interval_days=0, reps=0, due_at=T0, fsrs_state=None, fsrs_step=None, stability=None, difficulty=None, last_review_at=None)


def step(card, grade, now):
    r = srs.review(card, grade, now)
    return {**card, **r, "last_review_at": now}, r


def test_fsrs_is_used_and_intervals_grow_on_good():
    c, now, days = dict(NEW), T0, []
    for _ in range(8):
        c, r = step(c, 2, now); assert r["algo"] == "fsrs"
        now = c["due_at"]; days.append((c["due_at"] - (c["last_review_at"])).total_seconds() / 86400)
    assert days[0] < 0.1 and days[-1] > days[3] > days[1], days          # minutes first, then days, then weeks


def test_again_resets_reps_and_shortens_the_gap_and_easy_beats_good():
    c, now = dict(NEW), T0
    for _ in range(5):
        c, _r = step(c, 2, now); now = c["due_at"]
    again, ra = step(c, 0, now); good, rg = step(c, 2, now); easy, re_ = step(c, 3, now); hard, rh = step(c, 1, now)
    assert ra["reps"] == 0 and ra["due_at"] < rh["due_at"] < rg["due_at"] < re_["due_at"]
    assert again["stability"] < c["stability"] < good["stability"]


def test_old_sm2_card_is_bootstrapped_not_reset():
    old = dict(NEW, ease=2.5, interval_days=30, reps=5, due_at=T0, last_review_at=T0 - timedelta(days=30))
    r = srs.review(old, 2, T0)
    assert r["algo"] == "fsrs" and r["interval_days"] > 20 and r["reps"] == 6      # a 30-day card stays long, not back to day 1


def test_falls_back_to_sm2_when_fsrs_is_unavailable(monkeypatch):
    monkeypatch.setattr(srs, "FSRS_OK", False)
    r = srs.review(dict(NEW), 2, T0)
    assert r["algo"] == "sm2" and r["interval_days"] == 1 and r["reps"] == 1
    monkeypatch.setattr(srs, "FSRS_OK", True)
    monkeypatch.setattr(srs, "_SCHED", None)                                       # broken library: still never loses the review
    assert srs.review(dict(NEW), 2, T0)["algo"] == "sm2"


def test_bad_grade_rejected():
    with pytest.raises(ValueError):
        srs.review(dict(NEW), 9, T0)


def test_own_arabic_normaliser_folds_spelling_variants():
    from app.orchestration.study import tokenize
    assert tokenize("الأَمْعَاءُ") == tokenize("الامعاء") == tokenize("امعاء")           # diacritics, alef forms, al-
    assert tokenize("المعدة") == tokenize("معده") and tokenize("مَرْمَى") == tokenize("مرمي")   # ta marbuta and alef maqsura
    assert tokenize("٣٠ يوم") == tokenize("30 يوم")                                    # Arabic-Indic digits
