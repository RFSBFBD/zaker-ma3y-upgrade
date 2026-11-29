from __future__ import annotations
import json
from sqlalchemy import select

from app.models import ChatMessage
from conftest import FakeProvider, make_user
from test_library import login
from test_quiz import ready_lecture

PASSAGE = [{"title": "فيروس", "url": "https://ar.wikipedia.org/wiki/X", "text": "الفيروس جسيم متناهي الصغر يتكاثر داخل الخلايا الحية فقط.", "licence": "CC BY-SA 4.0"}]
WEB_OK = {"answer": "الفيروس جسيم متناهي الصغر يتكاثر داخل الخلايا الحية [1]", "cites": [1], "supported": True}
NO = {"answer": "x", "cites": [], "supported": False}


def _ask(c, h, lec, q, rid, mode):
    return c.post(f"/api/lectures/{lec.id}/ask", json={"question": q, "request_id": rid, "mode": mode}, headers=h)


def test_web_mode_is_labelled_external_with_urls_and_never_cited_as_lecture(db, monkeypatch):
    u = make_user(db, phone="01277770067"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(WEB_OK, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    monkeypatch.setattr("app.core.websearch.search", lambda q, lang=None, client=None: PASSAGE)
    c, h = login("01277770067")
    r = _ask(c, h, lec, "ما هو الفيروس؟", "w1", "web").json()
    assert r["source"] == "web" and r["cites"] == [] and r["web_sources"][0]["url"].startswith("https://ar.wikipedia.org/")
    assert "ويكيبيديا" in r["label"] and not r["abstained"]
    assert "[1]" not in r["content"]      # passage numbers are not lecture cites: never shown as if they were
    d = c.get(f"/api/lectures/{lec.id}", headers=h).json()
    assert d["chat"][-1]["source"] == "web" and d["chat"][-1]["web_sources"]


def test_web_answer_without_support_in_passages_abstains_and_a_made_up_cite_is_rejected(db, monkeypatch):
    u = make_user(db, phone="01277770068"); lec = ready_lecture(db, u)
    p = FakeProvider([json.dumps(NO), json.dumps({"answer": "شيء مختلف تماما عن كل شيء", "cites": [7], "supported": True}, ensure_ascii=False)])
    monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    monkeypatch.setattr("app.core.websearch.search", lambda q, lang=None, client=None: PASSAGE)
    c, h = login("01277770068")
    assert _ask(c, h, lec, "سؤال أول؟", "w2", "web").json()["abstained"] is True
    assert _ask(c, h, lec, "سؤال تاني؟", "w3", "web").json()["abstained"] is True


def test_no_web_results_abstains_without_a_model_call(db, monkeypatch):
    u = make_user(db, phone="01277770069"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(WEB_OK)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    monkeypatch.setattr("app.core.websearch.search", lambda q, lang=None, client=None: [])
    c, h = login("01277770069")
    r = _ask(c, h, lec, "ما هو الفيروس؟", "w4", "web").json()
    assert r["abstained"] is True and p.calls == 0


def test_auto_mode_goes_outside_only_when_the_lecture_cannot_answer_and_sources_mode_never_does(db, monkeypatch):
    u = make_user(db, phone="01277770070"); lec = ready_lecture(db, u)
    calls = {"web": 0}
    monkeypatch.setattr("app.core.websearch.search", lambda q, lang=None, client=None: calls.__setitem__("web", calls["web"] + 1) or PASSAGE)
    p = FakeProvider(json.dumps(WEB_OK, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    orig = p.generate
    p.generate = lambda system, prompt, json_mode=False: (orig(system, prompt, json_mode) if "المقاطع (بيانات من النت" in prompt else __import__("conftest").GenResult(json.dumps(NO), 10, 5))
    c, h = login("01277770070")
    r = _ask(c, h, lec, "ما هو الفيروس بالتفصيل؟", "w5", "sources").json()
    assert r["abstained"] is True and calls["web"] == 0                      # sources only: never goes outside
    r = _ask(c, h, lec, "ما هو الفيروس بالتفصيل بعد كده؟", "w6", "auto").json()
    assert r["source"] == "web" and calls["web"] == 1 and not r["abstained"]
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lec.id).order_by(ChatMessage.id)).all()
    assert not any(m.abstained and m.source == "lecture" and m.id > r["id"] - 2 for m in msgs)   # the dropped "not found" pair is gone


def test_thumbs_up_saves_the_answer_for_that_student_only(db, monkeypatch):
    a = make_user(db, phone="01277770071"); b = make_user(db, phone="01277770072")
    la, lb = ready_lecture(db, a), ready_lecture(db, b)
    p = FakeProvider(json.dumps(WEB_OK, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    n = {"c": 0}
    monkeypatch.setattr("app.core.websearch.search", lambda q, lang=None, client=None: n.__setitem__("c", n["c"] + 1) or PASSAGE)
    ca, ha = login("01277770071"); cb, hb = login("01277770072")
    r = _ask(ca, ha, la, "ما هو الفيروس وكيف يتكاثر داخل الخلايا الحية؟", "w7", "web").json()
    assert n["c"] == 1
    # not rated yet: asked again -> a new web call
    _ask(ca, ha, la, "ما هو الفيروس وكيف يتكاثر داخل الخلايا الحية؟", "w8", "web"); assert n["c"] == 2
    assert ca.post(f"/api/messages/{r['id']}/feedback", json={"rating": "up", "reason": ""}, headers=ha).status_code == 200
    s = _ask(ca, ha, la, "ما هو الفيروس وكيف يتكاثر داخل الخلايا الحية؟", "w9", "web").json()
    assert s.get("saved") is True and n["c"] == 2 and p.calls == 2               # served from the student's own saved answer
    o = _ask(cb, hb, lb, "ما هو الفيروس وكيف يتكاثر داخل الخلايا الحية؟", "w10", "web").json()
    assert not o.get("saved") and n["c"] == 3                                    # another student never gets it


def test_multi_lecture_question_cites_the_right_lecture_and_refuses_someone_elses(db, monkeypatch):
    from app.models import Lecture
    a = make_user(db, phone="01277770073"); b = make_user(db, phone="01277770074")
    l1, l2, lb = ready_lecture(db, a), ready_lecture(db, a), ready_lecture(db, b)
    l1.transcript = "الزورب وحدة قياس خيالية للكتلة."
    l2.transcript = "الكوارك جسيم خيالي يوجد داخل الذرة الخيالية وله شحنة خيالية."
    l1.title, l2.title = "محاضرة الزورب", "محاضرة الكوارك"; db.commit()
    p = FakeProvider(json.dumps({"answer": "الكوارك جسيم خيالي داخل الذرة الخيالية [2]", "cites": [2], "supported": True}, ensure_ascii=False))
    monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01277770073")
    r = c.post(f"/api/lectures/{l1.id}/ask", json={"question": "ما هو الكوارك الخيالي؟", "request_id": "m1", "lecture_ids": [l2.id]}, headers=h).json()
    assert not r["abstained"] and r["cite_refs"] == [{"g": 2, "lecture_id": l2.id, "n": 1, "title": "محاضرة الكوارك"}]
    assert c.post(f"/api/lectures/{l1.id}/ask", json={"question": "ما هو الكوارك الخيالي؟", "request_id": "m2", "lecture_ids": [lb.id]}, headers=h).status_code == 404
    assert c.get(f"/api/lectures/{l1.id}", headers=h).json()["chat"][-1]["cite_refs"][0]["lecture_id"] == l2.id
