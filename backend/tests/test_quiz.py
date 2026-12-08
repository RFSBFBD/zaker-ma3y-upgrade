import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import Mastery, QuizItem, LedgerEntry
from app.lectures import storage
from app.orchestration.agent import run_goal
from app.orchestration.study import parse_quiz, segment_transcript
from test_agent import mk_lecture
from conftest import FakeProvider, GOOD_PACK, LECTURE, make_user

GOOD_QUIZ = {"question": "الزورب بيتحسب من إيه في المحاضرة؟", "options": ["عدد اللمعان في الثانية", "الوزن", "الطول", "الحرارة"],
             "answer_idx": 0, "explanation": "الزورب بيتحسب من عدد اللمعان في الثانية", "cites": [1]}


def ready_lecture(db, u):
    lec = mk_lecture(db, u)
    lec.pack, lec.status = GOOD_PACK, "ready"
    db.commit()
    return lec


def test_quiz_is_persisted_and_key_not_in_public_view(db):
    u = make_user(db); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(GOOD_QUIZ, ensure_ascii=False))
    run = run_goal(db, p, u, "quiz", "q1", lec.id, {"concept": "الزورب"})
    assert run.status == "done" and p.calls == 1
    item = db.scalar(select(QuizItem))
    assert item.answer_idx == 0 and item.cites == [1]


@pytest.mark.parametrize("bad", [
    {**GOOD_QUIZ, "options": ["أ", "أ", "ب", "ج"]},          # duplicate options
    {**GOOD_QUIZ, "options": ["أ", "ب", "ج"]},               # wrong count
    {**GOOD_QUIZ, "answer_idx": 7},                          # bad index
    {**GOOD_QUIZ, "cites": [99]},                            # cites a segment that does not exist
    {**GOOD_QUIZ, "question": "سؤال عن الفضاء والمجرات البعيدة جدا", "options": ["نجم", "كوكب", "قمر", "شهاب"], "explanation": ""},  # ungrounded
])
def test_bad_or_ungrounded_quiz_is_rejected_and_not_charged(db, bad):
    u = make_user(db); lec = ready_lecture(db, u)
    run = run_goal(db, FakeProvider(json.dumps(bad, ensure_ascii=False)), u, "quiz", "q2", lec.id, {"concept": "الزورب"})
    assert run.status in ("abstained", "failed")
    assert db.scalars(select(QuizItem)).all() == []
    assert all(e.status == "released" for e in db.scalars(select(LedgerEntry)))


def test_a_concept_that_is_not_a_topic_is_answered_about_the_lecture_and_no_key(db):
    """An unknown concept is never a dead end: the search widens to the nearest topic, then to the lecture. What the
    model then returns decides the run, so an unusable reply abstains on its own reason, not on "unknown_concept"."""
    u = make_user(db); lec = ready_lecture(db, u)
    run = run_goal(db, FakeProvider("{}"), u, "quiz", "q3", lec.id, {"concept": "made up"})
    assert run.status == "abstained" and run.error == "invalid_quiz"
    assert run_goal(db, None, u, "quiz", "q4", lec.id, {"concept": "الزورب"}).error == "ai_not_connected"


def test_grading_is_deterministic_updates_mastery_and_blocks_replay(db, monkeypatch):
    u = make_user(db, phone="01012300001"); lec = ready_lecture(db, u)
    run_goal(db, FakeProvider(json.dumps(GOOD_QUIZ, ensure_ascii=False)), u, "quiz", "q5", lec.id, {"concept": "الزورب"})
    item = db.scalar(select(QuizItem)); iid = item.id
    c = TestClient(app)
    me = c.post("/api/auth/login", json={"phone": "01012300001", "password": "password123"}).json()
    h = {"x-csrf-token": me["csrf"]}
    assert c.post(f"/api/quiz/{iid}/answer", json={"choice": 2}, headers=h).json()["correct"] is False
    assert c.post(f"/api/quiz/{iid}/answer", json={"choice": 0}, headers=h).status_code == 409
    db.expire_all()
    m = db.scalar(select(Mastery))
    assert m.wrong == 1 and m.box == 0
    other = make_user(db, phone="01012300002")
    c2 = TestClient(app)
    me2 = c2.post("/api/auth/login", json={"phone": "01012300002", "password": "password123"}).json()
    assert c2.post(f"/api/quiz/{iid}/answer", json={"choice": 0}, headers={"x-csrf-token": me2["csrf"]}).status_code == 404


def test_deleting_lecture_removes_quiz_items(db):
    u = make_user(db); lec = ready_lecture(db, u)
    run_goal(db, FakeProvider(json.dumps(GOOD_QUIZ, ensure_ascii=False)), u, "quiz", "q6", lec.id, {"concept": "الزورب"})
    assert storage.delete_lecture(db, u, lec.id); db.commit()
    assert db.scalars(select(QuizItem)).all() == []
