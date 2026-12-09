from __future__ import annotations
import json
from sqlalchemy import select

from app.models import QaCache, SharedAnswer, ChatMessage
from conftest import FakeProvider, make_user
from test_library import login
from test_quiz import ready_lecture

ANS = {"answer": "الزورب هو وحدة قياس الكتلة الخيالية [1]", "cites": [1], "supported": True}


def _ask(c, h, lec, q, rid):
    return c.post(f"/api/lectures/{lec.id}/ask", json={"question": q, "request_id": rid}, headers=h).json()


def test_reworded_question_reuses_the_stored_answer_but_a_different_question_does_not(db, monkeypatch):
    u = make_user(db, phone="01277770061"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01277770061")
    _ask(c, h, lec, "ما هي وحدة قياس الكتلة الخيالية في النظام؟", "a1"); assert p.calls == 1
    r = _ask(c, h, lec, "ما هي وحدة قياس الكتلة الخيالية في هذا النظام؟", "a2")          # reworded
    assert r["cached"] is True and p.calls == 1
    _ask(c, h, lec, "ما هي وحدة قياس الطاقة الخيالية في النظام؟", "a3")                  # one key word differs: a different question
    assert p.calls == 2


def test_a_different_number_is_a_different_question_and_flagged_answers_are_not_reused(db, monkeypatch):
    from app.learning.qa_cache import lookup_near
    u = make_user(db, phone="01277770062"); lec = ready_lecture(db, u)
    row = QaCache(lecture_id=lec.id, key="k1", question="كم عدد الخلايا في الوحدة الأولى من النظام 91", answer="91", cites=[1]); db.add(row); db.commit()
    assert lookup_near(db, lec.id, "كم عدد الخلايا في الوحدة الأولى من النظام 91؟", "ask") is not None
    assert lookup_near(db, lec.id, "كم عدد الخلايا في الوحدة الأولى من النظام 142؟", "ask") is None
    row.flagged = True; db.commit()
    assert lookup_near(db, lec.id, "كم عدد الخلايا في الوحدة الأولى من النظام 91؟", "ask") is None


def test_published_library_answer_is_served_with_credit_draft_is_not_and_nothing_crosses_students(db, monkeypatch):
    u = make_user(db, phone="01277770063"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01277770063")
    q = "ما هي المراحل الأربعة المعروفة لدورة الخلية الخيالية الكاملة"
    d = SharedAnswer(faculties=["*"], question=q, answer="G1 ثم S ثم G2 ثم M.", license="CC BY-SA 4.0", attribution="Open Textbook", source_url="https://example.org/x", status="draft")
    db.add(d); db.commit()
    from app.learning.qa_cache import lookup_shared
    assert lookup_shared(db, u.faculty_id, q) is None                                   # draft: never served
    d.status = "published"; db.commit()
    r = _ask(c, h, lec, q + "؟", "s2")
    assert r["source"] == "library" and "CC BY-SA 4.0" in r["content"] and "Open Textbook" in r["content"] and r["cites"] == []
    calls = p.calls
    _ask(c, h, lec, q + "؟", "s3")
    assert p.calls == calls                                                           # no model call for a library hit
    m = db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lec.id, ChatMessage.source == "library")).first()
    assert m is not None
    db.delete(d); db.commit()


def test_admin_suggestions_use_counts_and_need_a_click_to_change_anything(db, monkeypatch):
    from app.models import AiCallLog, AiProviderRow, ErrorLog
    from sqlalchemy import delete
    db.execute(delete(AiProviderRow)); db.execute(delete(AiCallLog)); db.commit()
    make_user(db, phone="01277770064", role="admin"); ac, ah = login("01277770064")
    pr = AiProviderRow(name="sg-a", kind="gemini", role="primary", priority=10, daily_usd=1.0); db.add(pr); db.commit()
    for i in range(10):
        db.add(AiCallLog(task="qa", provider="sg-a", model="m", ok=(i >= 5), error="" if i >= 5 else "TransientProviderError"))
    db.add(ErrorLog(user_id=None, source="provider", code="sg-recurring", detail="x", count=4)); db.commit()
    s = ac.get("/api/admin/suggestions").json()
    f = next(x for x in s if x["code"] == "provider_failing")
    assert f["failed"] == 5 and f["total"] == 10 and f["action"]["type"] == "demote_provider"
    assert any(x["code"] == "recurring_problem" for x in s)
    db.expire_all(); assert db.get(AiProviderRow, pr.id).priority == 10 and db.get(AiProviderRow, pr.id).role == "primary"      # nothing changed by itself
    assert ac.post("/api/admin/suggestions/apply", json={"action": "delete_everything"}, headers=ah).status_code == 422
    assert ac.post("/api/admin/suggestions/apply", json={"action": "demote_provider", "provider_id": pr.id}, headers=ah).json()["priority"] == 60
    db.expire_all(); assert db.get(AiProviderRow, pr.id).role == "fallback"
    db.execute(delete(AiProviderRow)); db.execute(delete(AiCallLog)); db.execute(delete(ErrorLog).where(ErrorLog.code == "sg-recurring")); db.commit()


def test_suggestions_are_admin_only(db):
    make_user(db, phone="01277770065")
    c, h = login("01277770065")
    assert c.get("/api/admin/suggestions").status_code in (401, 403)
