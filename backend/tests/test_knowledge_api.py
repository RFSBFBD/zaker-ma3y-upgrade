"""The medical library and the sourced answer, end to end through the API."""
from __future__ import annotations

import json

from sqlalchemy import select

from app.knowledge.grounding import NO_SUPPORT_TEXT
from app.models import ChatMessage, MedicalSource
from conftest import FakeProvider, make_user
from test_library import login
from test_quiz import ready_lecture

KB_TEXT = """# الجهاز الدوري
## الصمام المترالي
[ص 12]
الصمام المترالي قاعدته بين الأذين الأيسر والبطين الأيسر، وبيمنع رجوع الدم من البطين الأيسر للأذين الأيسر أثناء انقباض البطين.

انقباض البطين الأيسر بيرفع الضغط جوه البطين، وده اللي بيقفل الصمام المترالي.
"""

SOURCE = dict(title="كتاب التشريح التجريبي", text=KB_TEXT, licence="cc-by-4.0", attribution="مؤلف تجريبي، CC BY 4.0",
              url="https://example.org/book", authors="مؤلف تجريبي", publisher="ناشر تجريبي", year=2024, faculties=["*"])

GOOD = {"sentences": [{"text": "الصمام المترالي بين الأذين الأيسر والبطين الأيسر", "refs": ["K1"]},
                      {"text": "وبيمنع رجوع الدم من البطين الأيسر للأذين الأيسر", "refs": ["K1"]}], "abstain": False}
INVENTED = {"sentences": [{"text": "الصمام المترالي بيتصلح في 95% من الحالات", "refs": ["K1"]}], "abstain": False}
Q = "إيه وظيفة الصمام المترالي؟"


def add_source(c, h, **over):
    return c.post("/api/admin/knowledge/sources", json={**SOURCE, **over}, headers=h)


def published(c, h, **over):
    r = add_source(c, h, **over)
    assert r.status_code == 201, r.text
    sid = r.json()["id"]
    assert c.post(f"/api/admin/knowledge/sources/{sid}/publish", headers=h).status_code == 200
    return sid


def ask_sourced(c, h, lec, q=Q, rid="s1"):
    return c.post(f"/api/lectures/{lec.id}/ask-sourced", json={"question": q, "request_id": rid}, headers=h)


def test_a_draft_source_is_never_quoted_and_a_published_one_is(db, monkeypatch):
    u = make_user(db, phone="01280090111"); lec = ready_lecture(db, u)
    admin = make_user(db, phone="01280090112", role="admin", faculty="pharmacy")
    p = FakeProvider(json.dumps(GOOD, ensure_ascii=False))
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)
    ac, ah = login("01280090112")
    sc, sh = login("01280090111")
    assert add_source(ac, ah).status_code == 201                     # stored as a draft
    assert ac.get("/api/admin/knowledge/sources").json()["sources"][0]["status"] == "draft"
    assert sc.get("/api/knowledge/catalogue").json()["sources"] == []
    r = ask_sourced(sc, sh, lec)
    assert r.status_code == 200 and r.json()["abstained"] is True     # nothing published: no answer, no guess
    assert r.json()["content"].startswith(NO_SUPPORT_TEXT)
    sid = db.scalar(select(MedicalSource.id))
    assert ac.post(f"/api/admin/knowledge/sources/{sid}/publish", headers=ah).status_code == 200
    assert len(sc.get("/api/knowledge/catalogue").json()["sources"]) == 1
    r = ask_sourced(sc, sh, lec, rid="s2")
    body = r.json()
    assert r.status_code == 200 and body["abstained"] is False
    assert body["sources"] and body["sources"][0]["kind"] == "source" and body["sources"][0]["page"] == "12"
    assert "CC BY 4.0" in body["content"] and "كتاب التشريح التجريبي" in body["content"]
    assert len(body["sentences"]) == 2 and body["sentences"][0]["refs"] == [1]
    m = db.scalars(select(ChatMessage).where(ChatMessage.role == "assistant").order_by(ChatMessage.id.desc())).first()
    assert m.source == "kb" and m.grounding["sources"][0]["licence"] == "cc-by-4.0"


def test_a_sentence_with_an_invented_figure_abstains_instead_of_being_shown(db, monkeypatch):
    u = make_user(db, phone="01280090121"); lec = ready_lecture(db, u)
    admin = make_user(db, phone="01280090122", role="admin"); db.commit()
    ac, ah = login("01280090122"); sc, sh = login("01280090121")
    published(ac, ah)
    p = FakeProvider(json.dumps(INVENTED, ensure_ascii=False))
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)
    body = ask_sourced(sc, sh, lec).json()
    assert body["abstained"] is True and body["content"] == NO_SUPPORT_TEXT and body["sentences"] == []


def test_the_model_abstaining_on_its_own_is_respected(db, monkeypatch):
    u = make_user(db, phone="01280090131"); lec = ready_lecture(db, u)
    make_user(db, phone="01280090132", role="admin"); db.commit()
    ac, ah = login("01280090132"); sc, sh = login("01280090131")
    published(ac, ah)
    p = FakeProvider(json.dumps({"sentences": [], "abstain": True}))
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)
    body = ask_sourced(sc, sh, lec).json()
    assert body["abstained"] is True and body["content"] == NO_SUPPORT_TEXT


def test_a_licence_that_forbids_commercial_use_is_refused(db):
    make_user(db, phone="01280090141", role="admin"); db.commit()
    ac, ah = login("01280090141")
    r = add_source(ac, ah, licence="cc-by-nc-sa")
    assert r.status_code == 422 and r.json()["detail"]["code"] == "licence_not_allowed"
    assert add_source(ac, ah, url="http://example.org").json()["detail"]["code"] == "bad_url"
    assert add_source(ac, ah, text="قصير").status_code == 422      # refused by request validation before any storage
    assert add_source(ac, ah).status_code == 201
    assert add_source(ac, ah).json()["detail"]["code"] == "duplicate_source"


def test_a_student_cannot_add_a_source(db):
    make_user(db, phone="01280090151"); db.commit()
    sc, sh = login("01280090151")
    assert add_source(sc, sh).status_code == 403


def test_retiring_keeps_the_source_row_for_answers_already_given(db):
    make_user(db, phone="01280090161", role="admin"); db.commit()
    ac, ah = login("01280090161")
    sid = published(ac, ah)
    assert ac.post(f"/api/admin/knowledge/sources/{sid}/retire", headers=ah).json()["status"] == "retired"
    assert db.get(MedicalSource, sid) is not None
    assert ac.get("/api/knowledge/catalogue").json()["sources"] == []


def test_admin_search_shows_what_would_be_quoted_with_its_credit_line(db):
    make_user(db, phone="01280090171", role="admin"); db.commit()
    ac, ah = login("01280090171")
    published(ac, ah)
    hits = ac.get("/api/admin/knowledge/search", params={"q": "الصمام المترالي"}).json()["hits"]
    assert hits and hits[0]["page"] == "12" and hits[0]["licence"] == "cc-by-4.0"
