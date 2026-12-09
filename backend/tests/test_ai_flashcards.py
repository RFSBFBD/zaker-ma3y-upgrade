from __future__ import annotations
import json
import pytest
from sqlalchemy import select

from app.models import Flashcard, LedgerEntry
from app.orchestration.agent import run_goal
from app.orchestration.study import parse_cards, segment_transcript
from test_agent import mk_lecture
from test_quiz import ready_lecture
from conftest import FakeProvider, LECTURE, make_user
from test_library import login

GOOD = {"cards": [{"front": "الزورب بيتحسب من إيه؟", "back": "من عدد اللمعان في الثانية", "cite": 1},
                  {"front": "الزورب بيتحسب من إيه؟", "back": "مكرر", "cite": 1}]}     # duplicate question is dropped


def test_ai_cards_are_saved_grounded_and_deduplicated(db):
    u = make_user(db); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(GOOD, ensure_ascii=False))
    run = run_goal(db, p, u, "flashcards", "f1", lec.id, {"concept": "الزورب"})
    assert run.status == "done" and p.calls == 1
    cards = db.scalars(select(Flashcard)).all()
    assert len(cards) == 1 and cards[0].source == "ai" and cards[0].lecture_id == lec.id and cards[0].user_id == u.id
    run = run_goal(db, FakeProvider(json.dumps(GOOD, ensure_ascii=False)), u, "flashcards", "f2", lec.id, {"concept": "الزورب"})
    assert len(db.scalars(select(Flashcard)).all()) == 1                                    # same question is not added twice


@pytest.mark.parametrize("bad", [
    {"cards": [{"front": "سؤال عن الفضاء والمجرات البعيدة", "back": "نجوم وكواكب وأقمار", "cite": 1}]},   # not supported by the cited text
    {"cards": [{"front": "الزورب بيتحسب من إيه؟", "back": "من عدد اللمعان", "cite": 99}]},                   # cite does not exist
    {"cards": [{"front": "x", "back": "y", "cite": 1}]},                                                      # too short
    {"cards": "nope"}, [], "not json at all",
])
def test_bad_or_ungrounded_cards_are_rejected_and_not_charged(db, bad):
    u = make_user(db); lec = ready_lecture(db, u)
    raw = bad if isinstance(bad, str) else json.dumps(bad, ensure_ascii=False)
    run = run_goal(db, FakeProvider(raw), u, "flashcards", "f3", lec.id, {"concept": "الزورب"})
    assert run.status in ("abstained", "failed") and db.scalars(select(Flashcard)).all() == []
    assert all(e.status == "released" for e in db.scalars(select(LedgerEntry)))


def test_a_concept_that_is_not_a_topic_is_answered_about_the_lecture_and_no_provider(db):
    """No "unknown_concept" refusal: the run widens to the nearest topic / the lecture and abstains on the model's own output."""
    u = make_user(db); lec = ready_lecture(db, u)
    run = run_goal(db, FakeProvider("{}"), u, "flashcards", "f4", lec.id, {"concept": "made up"})
    assert run.status == "abstained" and run.error == "no_lexical_support"
    assert run_goal(db, None, u, "flashcards", "f5", lec.id, {"concept": "الزورب"}).error == "ai_not_connected"


def test_parse_cards_caps_at_three_and_checks_types():
    segs = segment_transcript(LECTURE)
    many = {"cards": [{"front": f"سؤال رقم {i} عن المحاضرة", "back": "إجابة قصيرة", "cite": 1} for i in range(6)] + [{"front": 5, "back": "x", "cite": 1}, {"front": "سؤال صحيح هنا", "back": "إجابة", "cite": True}]}
    assert len(parse_cards(json.dumps(many, ensure_ascii=False), segs)) == 3


def test_endpoint_saves_cards_for_the_owner_only(db, monkeypatch):
    u = make_user(db, phone="01270000001"); make_user(db, phone="01270000002"); lec = ready_lecture(db, u)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(json.dumps(GOOD, ensure_ascii=False)))
    ac, ah = login("01270000001"); bc, bh = login("01270000002")
    assert bc.post(f"/api/lectures/{lec.id}/flashcards/generate", json={"concept": "الزورب", "request_id": "a"}, headers=bh).status_code == 404
    r = ac.post(f"/api/lectures/{lec.id}/flashcards/generate", json={"concept": "الزورب", "request_id": "a"}, headers=ah)
    assert r.status_code == 200 and r.json()["saved"] == 1 and r.json()["anchor"] == "الزورب" and r.json()["note"] is None
    assert len(ac.get("/api/flashcards").json()) == 1 and bc.get("/api/flashcards").json() == []
    monkeypatch.setattr("app.api.student.get_provider", lambda: None)
    assert ac.post(f"/api/lectures/{lec.id}/flashcards/generate", json={"concept": "الزورب", "request_id": "b"}, headers=ah).status_code == 422


def test_auto_cards_with_an_empty_concept_never_quote_an_empty_word(db, monkeypatch):
    """Leaving the concept empty is a request for the whole lecture, so there are no words to quote back: the sentence
    used to be formatted with an empty string and reached the student as «» (found in the live run on b2ec033)."""
    u = make_user(db, phone="01270000004"); lec = ready_lecture(db, u)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(json.dumps(GOOD, ensure_ascii=False)))
    c, h = login("01270000004")
    r = c.post(f"/api/lectures/{lec.id}/flashcards/generate", json={"concept": "", "request_id": "auto1"}, headers=h)
    body = r.json()
    assert r.status_code == 200 and body["saved"] >= 1, body
    assert body["note"] and "«»" not in body["note"], body["note"]


def test_abstained_answers_always_carry_a_cites_list(db, monkeypatch):
    """Found in the real-AI Chrome run: an abstained answer came back with cites=null and the page failed to render the
    'ask from general knowledge' button. The API must return [] for it, both live and when the chat is reloaded."""
    u = make_user(db, phone="01270000003"); lec = ready_lecture(db, u)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider("{}"))
    c, h = login("01270000003")
    r = c.post(f"/api/lectures/{lec.id}/ask", json={"question": "من هو أول رئيس للولايات المتحدة الأمريكية؟", "request_id": "ab1"}, headers=h)
    assert r.status_code == 200 and r.json()["abstained"] is True and r.json()["cites"] == []
    chat = c.get(f"/api/lectures/{lec.id}").json()["chat"]
    assert all(isinstance(m["cites"], list) for m in chat) and any(m["abstained"] for m in chat)


def test_cards_abstain_says_what_happened_instead_of_service_busy(db, monkeypatch):
    """Issue #26: an abstain was shown to the student as «الخدمة مشغولة», so a lecture that simply lacks the concept looked
    like an outage and the student retried the same paid call. The 422 must carry a sentence about the lecture and the
    student's own concept, and must never be the generic busy line."""
    from app.core.errorlog import FRIENDLY
    u = make_user(db, phone="01270000003"); lec = ready_lecture(db, u)
    ungrounded = {"cards": [{"front": "سؤال عن الفضاء والمجرات البعيدة", "back": "نجوم وكواكب وأقمار", "cite": 1}]}
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(json.dumps(ungrounded, ensure_ascii=False)))
    ac, ah = login("01270000003")
    r = ac.post(f"/api/lectures/{lec.id}/flashcards/generate", json={"concept": "الزورب", "request_id": "abstain"}, headers=ah)
    assert r.status_code == 422
    body = r.json()["detail"]
    assert body["code"] == "no_grounded_cards"
    assert body["message"] != FRIENDLY and "الخدمة مشغولة" not in body["message"]
    assert "الزورب" in body["message"] and "المحاضرة" in body["message"]
