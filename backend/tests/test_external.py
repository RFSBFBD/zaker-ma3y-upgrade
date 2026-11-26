from __future__ import annotations
import json
from sqlalchemy import select

from app.models import ChatMessage, LedgerEntry
from app.orchestration.agent import run_goal
from app.orchestration.study import parse_external
from test_quiz import ready_lecture
from conftest import FakeProvider, make_user
from test_library import login

EXT = {"answer": "الكلية بتنظم توازن السوائل والأملاح في الجسم.", "confidence": "medium"}


def test_parse_external_is_plain_text_with_a_confidence_and_no_cites():
    assert parse_external(json.dumps(EXT, ensure_ascii=False)) == EXT
    assert parse_external(json.dumps({"answer": "نص طويل كفاية", "confidence": "sure"}, ensure_ascii=False))["confidence"] == "low"
    for bad in ("not json", "[]", json.dumps({"answer": ""}), json.dumps({"confidence": "high"})):
        assert parse_external(bad) is None


def test_external_answer_is_saved_labelled_uncited_and_charged(db):
    u = make_user(db); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(EXT, ensure_ascii=False))
    run = run_goal(db, p, u, "external", "e1", lec.id, {"question": "إيه وظيفة الكلية بشكل عام؟"})
    assert run.status == "done" and p.calls == 1
    a = db.scalars(select(ChatMessage).where(ChatMessage.role == "assistant")).one()
    assert a.source == "external" and not a.cites and not a.abstained
    assert any(e.kind == "question" and e.status != "released" for e in db.scalars(select(LedgerEntry)))


def test_bad_output_saves_nothing_and_no_provider_fails_clearly(db):
    u = make_user(db); lec = ready_lecture(db, u)
    assert run_goal(db, FakeProvider("garbage"), u, "external", "e2", lec.id, {"question": "سؤال عام هنا"}).status == "failed"
    assert db.scalars(select(ChatMessage)).all() == []
    assert run_goal(db, None, u, "external", "e3", lec.id, {"question": "سؤال عام هنا"}).error == "ai_not_connected"


def test_endpoint_label_privacy_and_chat_source(db, monkeypatch):
    u = make_user(db, phone="01230000901"); make_user(db, phone="01230000902"); lec = ready_lecture(db, u)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(json.dumps(EXT, ensure_ascii=False)))
    c, h = login("01230000901"); o, oh = login("01230000902")
    body = {"question": "إيه وظيفة الكلية بشكل عام؟", "request_id": "x1"}
    assert o.post(f"/api/lectures/{lec.id}/ask-external", json=body, headers=oh).status_code == 404
    assert c.post(f"/api/lectures/{lec.id}/ask-external", json={**body, "question": "؟"}, headers=h).status_code == 422
    r = c.post(f"/api/lectures/{lec.id}/ask-external", json=body, headers=h)
    assert r.status_code == 200 and r.json()["source"] == "external" and r.json()["cites"] == [] and "من خارج المحاضرة" in r.json()["label"]
    chat = c.get(f"/api/lectures/{lec.id}", headers=h).json()["chat"]
    assert [m["source"] for m in chat if m["role"] == "assistant"] == ["external"]
