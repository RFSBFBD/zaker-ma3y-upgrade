import json
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.learning import clarify
from app.main import app
from app.models import ChatMessage, Mastery
from test_quiz import ready_lecture
from conftest import FakeProvider, make_user


def login(phone):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"phone": phone, "password": "password123"})
    return c, {"x-csrf-token": r.json()["csrf"]}


ANS = json.dumps({"answer": "الزورب ببساطة هو عدد اللمعان في الثانية", "cites": [1], "supported": True}, ensure_ascii=False)


def test_pick_concept_prefers_title_overlap_and_can_find_nothing():
    cs = ["الزورب", "اللمعان", "الوحدات"]
    assert clarify.pick_concept("الزورب", "كلام", cs) == "الزورب"
    assert clarify.pick_concept("عنوان", "بيتحسب من عدد اللمعان", cs) == "اللمعان"
    assert clarify.pick_concept("حاجة تانية", "نص مختلف تمامًا", cs) is None


def test_clarify_marks_concept_asks_simpler_and_returns_concept(db, monkeypatch):
    u = make_user(db, phone="01012300021"); lec = ready_lecture(db, u)
    p = FakeProvider(ANS)
    monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01012300021")
    r = c.post(f"/api/lectures/{lec.id}/clarify", json={"section": 0, "request_id": "c1"}, headers=h)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["concept"] == "الزورب" and j["intent"] == "simplify" and j["cites"] == [1] and not j["abstained"]
    assert "بسّط" in p.prompts[0] and "الزورب" in p.prompts[0]          # the section title came from the stored pack
    m = db.scalar(select(Mastery).where(Mastery.user_id == u.id, Mastery.concept == "الزورب"))
    assert m.wrong == 1 and m.box == 0                                  # self-rating: not understood
    # same request id is idempotent: no second model call
    c.post(f"/api/lectures/{lec.id}/clarify", json={"section": 0, "request_id": "c1"}, headers=h)
    assert p.calls == 1


def test_clarify_rejects_bad_section_other_users_and_missing_csrf(db, monkeypatch):
    u = make_user(db, phone="01012300022"); lec = ready_lecture(db, u); make_user(db, phone="01012300023")
    p = FakeProvider(ANS); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    a, ha = login("01012300022"); b, hb = login("01012300023")
    assert a.post(f"/api/lectures/{lec.id}/clarify", json={"section": 9, "request_id": "x"}, headers=ha).status_code == 422
    assert a.post(f"/api/lectures/{lec.id}/clarify", json={"section": -1, "request_id": "x"}, headers=ha).status_code == 422
    assert b.post(f"/api/lectures/{lec.id}/clarify", json={"section": 0, "request_id": "x"}, headers=hb).status_code == 404
    assert a.post(f"/api/lectures/{lec.id}/clarify", json={"section": 0, "request_id": "x"}).status_code == 403
    assert p.calls == 0


def test_clarify_with_no_key_is_an_honest_error_and_still_records_the_rating(db, monkeypatch):
    u = make_user(db, phone="01012300024"); lec = ready_lecture(db, u)
    monkeypatch.setattr("app.api.student.get_provider", lambda: None)
    c, h = login("01012300024")
    r = c.post(f"/api/lectures/{lec.id}/clarify", json={"section": 0, "request_id": "n1"}, headers=h)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "ai_not_connected" and "الخدمة مشغولة" in json.dumps(r.json(), ensure_ascii=False)
    assert db.scalar(select(ChatMessage)) is None
    db.expire_all()
    assert db.scalar(select(Mastery).where(Mastery.user_id == u.id)).wrong == 1
