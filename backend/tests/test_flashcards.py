from __future__ import annotations
from datetime import datetime, timedelta, timezone
from sqlalchemy import select

from app.learning import srs
from app.models import Flashcard, Lecture, Subject
from conftest import make_user
from test_library import login

T0 = datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_sm2_schedule_is_deterministic_and_forgetting_resets():
    e, i, r, due = srs.next_state(2.5, 0, 0, 2, T0); assert (i, r, due) == (1, 1, T0 + timedelta(days=1)) and abs(e - 2.5) < 1e-9
    e, i, r, due = srs.next_state(e, i, r, 2, T0); assert (i, r) == (6, 2)
    e2, i2, r2, due2 = srs.next_state(e, i, r, 2, T0); assert r2 == 3 and i2 == round(6 * e) and i2 > 6      # grows by the ease factor
    ea, ia, ra, da = srs.next_state(e2, i2, r2, 0, T0); assert (ia, ra) == (0, 0) and da == T0 + timedelta(minutes=10) and ea < e2   # again: restart
    easy = srs.next_state(2.5, 6, 2, 3, T0); good = srs.next_state(2.5, 6, 2, 2, T0); hard = srs.next_state(2.5, 6, 2, 1, T0)
    assert easy[1] > good[1] > hard[1] and easy[0] > good[0] > hard[0]                                          # easy > good > hard
    low = 2.5
    for _ in range(30):
        low = srs.next_state(low, 3, 3, 0, T0)[0]
    assert low == srs.MIN_EASE                                                                                  # ease never below 1.3
    try:
        srs.next_state(2.5, 0, 0, 9, T0); assert False
    except ValueError:
        pass


def test_flashcard_api_privacy_validation_review_and_stats(db):
    a = make_user(db, phone="01260000001"); make_user(db, phone="01260000002")
    ac, ah = login("01260000001"); bc, bh = login("01260000002")
    assert ac.get("/api/flashcards").json() == []
    assert ac.post("/api/flashcards", json={"front": "q", "back": "a"}).status_code in (401, 403)              # CSRF
    assert ac.post("/api/flashcards", json={"front": "", "back": "a"}, headers=ah).status_code == 422
    assert ac.post("/api/flashcards", json={"front": "x" * 501, "back": "a"}, headers=ah).status_code == 422
    c = ac.post("/api/flashcards", json={"front": "  ما هو الكبد؟ ", "back": "عضو"}, headers=ah).json()
    assert c["front"] == "ما هو الكبد؟" and c["reps"] == 0
    assert [x["id"] for x in ac.get("/api/flashcards/due").json()] == [c["id"]]                                  # new cards are due now
    assert ac.get("/api/flashcards/stats").json() == {"total": 1, "due": 1, "reviewed_today": 0}
    assert bc.get("/api/flashcards").json() == [] and bc.put(f"/api/flashcards/{c['id']}", json={"front": "x", "back": "y"}, headers=bh).status_code == 404
    assert bc.post(f"/api/flashcards/{c['id']}/review", json={"grade": 2}, headers=bh).status_code == 404 and bc.delete(f"/api/flashcards/{c['id']}", headers=bh).status_code == 404
    assert ac.post(f"/api/flashcards/{c['id']}/review", json={"grade": 7}, headers=ah).status_code == 422
    r = ac.post(f"/api/flashcards/{c['id']}/review", json={"grade": 2}, headers=ah).json(); assert r["reps"] == 1 and r["interval_days"] == 0   # FSRS: first Good = a learning step (10 min), not a day
    assert ac.get("/api/flashcards/due").json() == []                                                            # scheduled for tomorrow
    assert ac.get("/api/flashcards/stats").json() == {"total": 1, "due": 0, "reviewed_today": 1}
    r = ac.post(f"/api/flashcards/{c['id']}/review", json={"grade": 0}, headers=ah).json(); assert r["reps"] == 0
    s = Subject(user_id=a.id, name="s"); db.add(s); db.flush()
    lec = Lecture(user_id=a.id, subject_id=s.id, title="L", source="text"); db.add(lec); db.commit()
    assert ac.post("/api/flashcards", json={"front": "q", "back": "a", "lecture_id": lec.id}, headers=ah).status_code == 201
    assert bc.post("/api/flashcards", json={"front": "q", "back": "a", "lecture_id": lec.id}, headers=bh).status_code == 404   # not their lecture
    assert len(ac.get(f"/api/flashcards?lecture_id={lec.id}").json()) == 1
    assert ac.delete(f"/api/flashcards/{c['id']}", headers=ah).status_code == 204 and ac.get("/api/flashcards/stats").json()["total"] == 1
