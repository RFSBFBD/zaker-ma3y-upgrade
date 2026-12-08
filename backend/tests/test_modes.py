from __future__ import annotations
import json
import pytest
from sqlalchemy import select

from app.models import ChatMessage, QuizItem
from app.orchestration.study import parse_quiz, segment_transcript
from test_quiz import ready_lecture, GOOD_QUIZ
from conftest import FakeProvider, LECTURE, make_user
from test_library import login

ANS = {"answer": "الزورب بيتحسب من عدد اللمعان في الثانية", "cites": [1], "supported": True}
TF = {**GOOD_QUIZ, "question": "الزورب بيتحسب من عدد اللمعان في الثانية", "options": ["صح", "غلط"], "answer_idx": 0}


class Spy(FakeProvider):
    def generate(self, system, prompt, **kw):
        self.prompts = getattr(self, "prompts", []) + [prompt]
        return super().generate(system, prompt, **kw)


def test_parse_quiz_two_options_only_when_asked():
    segs = segment_transcript(LECTURE)
    raw = json.dumps(TF, ensure_ascii=False)
    assert parse_quiz(raw, segs) is None and parse_quiz(raw, segs, 2).options == ["صح", "غلط"]


@pytest.mark.parametrize("mode,depth,word", [("quick", "beginner", "سريعة"), ("exam", "advanced", "الامتحان"), ("definitions", "normal", "تعريفات"), ("detailed", "normal", "مفصل")])
def test_summary_modes_shape_the_prompt_and_are_not_stored_in_chat(db, monkeypatch, mode, depth, word):
    u = make_user(db, phone="01280000001"); lec = ready_lecture(db, u)
    p = Spy(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280000001")
    r = c.post(f"/api/lectures/{lec.id}/summary", json={"mode": mode, "depth": depth, "request_id": "s" + mode}, headers=h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["content"] and j["cites"] and not j["abstained"] and j["mode"] == mode
    assert word in p.prompts[-1] and db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lec.id)).all() == []


def test_summary_rejects_bad_options_other_users_and_ungrounded(db, monkeypatch):
    u = make_user(db, phone="01280000002"); make_user(db, phone="01280000003"); lec = ready_lecture(db, u)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(json.dumps({"answer": "الكواكب الغازية تدور حول الشمس", "cites": [1], "supported": True}, ensure_ascii=False)))
    c, h = login("01280000002"); o, oh = login("01280000003")
    assert c.post(f"/api/lectures/{lec.id}/summary", json={"mode": "x", "request_id": "a"}, headers=h).status_code == 422
    assert c.post(f"/api/lectures/{lec.id}/summary", json={"depth": "x", "request_id": "a"}, headers=h).status_code == 422
    assert o.post(f"/api/lectures/{lec.id}/summary", json={"request_id": "a"}, headers=oh).status_code == 404
    r = c.post(f"/api/lectures/{lec.id}/summary", json={"request_id": "b"}, headers=h)
    # An ungrounded summary is a refusal, not a summary: the page gets the error shape carrying the same Arabic sentence,
    # so it can offer a retry instead of showing the refusal as if it were the lecture's summary.
    assert r.status_code == 422 and r.json()["detail"]["code"] == "no_summary" and r.json()["detail"]["message"]


def test_quiz_types_count_and_difficulty(db, monkeypatch):
    u = make_user(db, phone="01280000004"); lec = ready_lecture(db, u)
    p = Spy(json.dumps(TF, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280000004")
    r = c.post(f"/api/lectures/{lec.id}/quiz", json={"concept": "الزورب", "request_id": "t", "qtype": "tf", "difficulty": "challenge"}, headers=h)
    assert r.status_code == 200 and r.json()["options"] == ["صح", "غلط"] and "تحدي" in p.prompts[-1] and "صح/غلط" in p.prompts[-1]
    assert "answer_idx" not in r.json()
    p2 = Spy(json.dumps(GOOD_QUIZ, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p2)
    r = c.post(f"/api/lectures/{lec.id}/quiz", json={"concept": "الزورب", "request_id": "m", "qtype": "case", "count": 3}, headers=h)
    assert r.status_code == 200 and len(r.json()["items"]) == 3 and "حالة" in p2.prompts[0]
    for bad in ({"qtype": "essay"}, {"count": 0}, {"count": 6}, {"difficulty": "hard"}):
        assert c.post(f"/api/lectures/{lec.id}/quiz", json={"concept": "الزورب", "request_id": "z", **bad}, headers=h).status_code == 422
    # a TF-shaped answer to an MCQ request is rejected, never saved
    n = len(db.scalars(select(QuizItem)).all())
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(json.dumps(TF, ensure_ascii=False)))
    assert c.post(f"/api/lectures/{lec.id}/quiz", json={"concept": "الزورب", "request_id": "q9"}, headers=h).status_code == 422
    db.expire_all(); assert len(db.scalars(select(QuizItem)).all()) == n
