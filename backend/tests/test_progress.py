from __future__ import annotations
from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.learning import mastery, stats
from app.models import Flashcard, StudyEvent, Subject
from test_quiz import ready_lecture
from conftest import make_user
from test_library import login


def D(n): return date(2026, 11, 26) - timedelta(days=n)


def test_streak_rules():
    t = D(0)
    assert stats.streak({t, D(1), D(2)}, t) == {"current": 3, "longest": 3, "active_today": True, "active_days": 3}
    assert stats.streak({D(1), D(2)}, t)["current"] == 2            # today not over yet: yesterday keeps it alive
    assert stats.streak({D(2), D(3)}, t)["current"] == 0            # a missed day breaks it
    assert stats.streak({D(0), D(1), D(5), D(6), D(7), D(8)}, t)["longest"] == 4
    assert stats.streak(set(), t) == {"current": 0, "longest": 0, "active_today": False, "active_days": 0}


def test_events_readiness_weak_strong_and_history(db):
    u = make_user(db, phone="01290000001"); lec = ready_lecture(db, u)
    from app.learning.mastery import concepts_of
    cs = concepts_of(lec); assert len(cs) >= 2
    o = stats.overview(db, u.id)
    assert o["streak"]["current"] == 0 and o["subjects"][0]["readiness"] == 0 and o["subjects"][0]["band"] == "low"
    assert o["subjects"][0]["coverage"] == 0 and len(o["subjects"][0]["weak"]) == len(cs)
    for _ in range(4): mastery.record(db, u.id, lec, cs[0], True)   # box 4
    mastery.record(db, u.id, lec, cs[1], False)
    db.commit()
    o = stats.overview(db, u.id); s = o["subjects"][0]
    assert o["streak"]["current"] == 1 and o["streak"]["active_today"]
    assert s["seen"] == 2 and s["readiness"] == round(100 * 1.0 / len(cs))
    assert [x["concept"] for x in s["strong"]] == [cs[0]] and cs[1] in [w["concept"] for w in s["weak"]]
    h = stats.history(db, u.id, 7)
    assert len(h) == 7 and h[0]["answered"] == 5 and h[0]["correct"] == 4 and h[1]["answered"] == 0


def test_day_boundary_uses_cairo_time(db):
    u = make_user(db, phone="01290000002")
    # 22:30 UTC on Nov 25 is 00:30 on Nov 26 in Cairo (UTC+2)
    db.add(StudyEvent(user_id=u.id, kind="card", correct=True, created_at=datetime(2026, 11, 25, 22, 30, tzinfo=timezone.utc))); db.commit()
    now = datetime(2026, 11, 26, 10, 0, tzinfo=timezone.utc)
    assert stats.history(db, u.id, 2, now)[0]["cards"] == 1


def test_api_is_private_and_card_reviews_count(db):
    a = make_user(db, phone="01290000003"); make_user(db, phone="01290000004")
    c, h = login("01290000003"); o, oh = login("01290000004")
    cid = c.post("/api/flashcards", json={"front": "س", "back": "ج"}, headers=h).json()["id"]
    assert c.post(f"/api/flashcards/{cid}/review", json={"grade": 2}, headers=h).status_code == 200
    ov = c.get("/api/progress/overview", headers=h).json()
    assert ov["streak"]["current"] == 1 and ov["streak"]["active_today"]
    assert c.get("/api/progress/history?days=3", headers=h).json()[0]["cards"] == 1
    assert o.get("/api/progress/overview", headers=oh).json()["streak"]["current"] == 0
    assert c.get("/api/progress/history?days=0", headers=h).status_code == 422
    from fastapi.testclient import TestClient
    from app.main import app
    assert TestClient(app).get("/api/progress/overview").status_code in (401, 403)
