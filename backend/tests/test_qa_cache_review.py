from __future__ import annotations
import json
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import ChatMessage, Lecture, LedgerEntry, QaCache, SharedAnswer
from conftest import FakeProvider, make_user
from test_library import login
from test_quiz import ready_lecture

ANS = {"answer": "الزورب هو وحدة قياس الكتلة الخيالية [1]", "cites": [1], "supported": True}
Q = "ما هي وحدة قياس الكتلة الخيالية؟"


def _ask(c, h, lec, q=Q, rid="r1"):
    return c.post(f"/api/lectures/{lec.id}/ask", json={"question": q, "request_id": rid}, headers=h)


def test_second_identical_question_is_served_from_the_platform_with_no_model_call(db, monkeypatch):
    u = make_user(db, phone="01280060111"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False))
    monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280060111")
    r1 = _ask(c, h, lec).json(); assert not r1.get("cached") and not r1["abstained"] and p.calls == 1
    r2 = _ask(c, h, lec, rid="r2").json()
    assert r2["cached"] is True and r2["content"] == r1["content"] and r2["cites"] == [1] and p.calls == 1     # no second call
    r3 = _ask(c, h, lec, q="وحدة قياس الكتلة الخيالية ما هي", rid="r3").json()                                 # different order, same tokens: still different key
    assert p.calls in (1, 2)
    chat = c.get(f"/api/lectures/{lec.id}").json()["chat"]
    assert sum(1 for m in chat if m["role"] == "assistant" and m["cached"]) >= 1
    # served-from-cache answers are not charged as a question
    charged = db.scalars(select(LedgerEntry).where(LedgerEntry.user_id == u.id, LedgerEntry.kind == "question", LedgerEntry.status != "released")).all()
    assert len(charged) == p.calls


def test_abstained_answers_and_other_students_never_use_the_cache(db, monkeypatch):
    u = make_user(db, phone="01280060122"); lec = ready_lecture(db, u); o = make_user(db, phone="01280060133"); lec2 = ready_lecture(db, o)
    p = FakeProvider("{}")
    monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280060122")
    assert _ask(c, h, lec, "من هو أول رئيس للولايات المتحدة الأمريكية؟").json()["abstained"] is True
    assert db.scalar(select(QaCache)) is None                                                                 # nothing cached from an abstain
    p2 = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p2)
    _ask(c, h, lec, rid="r9")
    c2, h2 = login("01280060133")
    r = _ask(c2, h2, lec2).json()
    assert not r.get("cached") and p2.calls == 2                                                               # the other student's lecture is a separate entry
    assert c2.post(f"/api/lectures/{lec.id}/ask", json={"question": Q, "request_id": "x"}, headers=h2).status_code == 404


def test_thumbs_down_stops_serving_and_thumbs_are_private_to_the_owner(db, monkeypatch):
    u = make_user(db, phone="01280060144"); lec = ready_lecture(db, u); o = make_user(db, phone="01280060155")
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280060144"); co, ho = login("01280060155")
    mid = _ask(c, h, lec).json()["id"]
    assert co.post(f"/api/messages/{mid}/feedback", json={"rating": "down"}, headers=ho).status_code == 404       # not his message
    assert c.post(f"/api/messages/{mid}/feedback", json={"rating": "meh"}, headers=h).status_code == 422
    assert c.post(f"/api/messages/{mid}/feedback", json={"rating": "down", "reason": "wrong"}, headers=h).status_code == 200
    assert db.scalar(select(QaCache)).flagged is True
    r = _ask(c, h, lec, rid="again").json()
    assert not r.get("cached") and p.calls == 2                                                                 # model asked again, fresh answer replaces it
    db.expire_all(); assert db.scalar(select(QaCache)).flagged is False
    assert [m["rating"] for m in c.get(f"/api/lectures/{lec.id}").json()["chat"] if m["id"] == mid] == ["down"]


def test_admin_queue_only_shows_admin_owned_lectures_review_edit_and_promote_draft_then_publish(db, monkeypatch):
    a = make_user(db, phone="01280060166", role="admin"); s = make_user(db, phone="01280060177", faculty="dentistry")
    la = ready_lecture(db, a); ls = ready_lecture(db, s)
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    ac, ah = login("01280060166"); sc, sh = login("01280060177")
    _ask(ac, ah, la); _ask(sc, sh, ls)
    assert db.scalars(select(QaCache)).all().__len__() == 2
    q = ac.get("/api/admin/qa-review").json()
    assert len(q) == 1 and q[0]["lecture_id"] == la.id                                                          # the student's answer is invisible to the admin
    student_entry = db.scalar(select(QaCache).where(QaCache.lecture_id == ls.id))
    for path in ("review", "reject", "promote"):
        assert ac.post(f"/api/admin/qa-review/{student_entry.id}/{path}", json={"faculties": ["*"], "license": "CC0-1.0", "source_url": "https://x.org"}, headers=ah).status_code == 404
    cid = q[0]["id"]
    assert sc.get("/api/admin/qa-review").status_code == 403
    assert ac.post(f"/api/admin/qa-review/{cid}/promote", json={"faculties": ["dentistry"], "license": "CC0-1.0", "source_url": "https://x.org/a"}, headers=ah).status_code == 409   # review first
    assert ac.post(f"/api/admin/qa-review/{cid}/review", json={"answer": "الزورب وحدة قياس الكتلة الخيالية (مصحّحة)"}, headers=ah).status_code == 200
    r = _ask(ac, ah, la, rid="z").json(); assert r["cached"] and r["reviewed"] and "مصحّحة" in r["content"]      # the corrected answer is served first
    bad = [{"faculties": [], "license": "CC0-1.0", "source_url": "https://x.org"}, {"faculties": ["*"], "license": "ALL-RIGHTS", "source_url": "https://x.org"},
           {"faculties": ["*"], "license": "CC-BY-4.0", "source_url": "https://x.org"}, {"faculties": ["*"], "license": "CC0-1.0", "source_url": "ftp://x"}]
    assert [ac.post(f"/api/admin/qa-review/{cid}/promote", json=b, headers=ah).status_code for b in bad] == [422] * 4
    ok = ac.post(f"/api/admin/qa-review/{cid}/promote", json={"faculties": ["dentistry"], "license": "CC-BY-4.0", "source_url": "https://x.org/a", "attribution": "Author, CC BY 4.0"}, headers=ah)
    assert ok.status_code == 201 and ok.json()["status"] == "draft"
    assert sc.get("/api/shared-answers").json() == []                                                           # draft: invisible to students
    sid = ok.json()["id"]
    assert sc.post(f"/api/admin/shared-answers/{sid}/publish", headers=sh).status_code == 403
    assert ac.post(f"/api/admin/shared-answers/{sid}/publish", headers=ah).status_code == 200
    sh_list = sc.get("/api/shared-answers").json()
    assert len(sh_list) == 1 and sh_list[0]["license"] == "CC-BY-4.0" and sh_list[0]["attribution"]
    other = make_user(db, phone="01280060188", faculty="pharmacy"); oc, _ = login("01280060188")
    assert oc.get("/api/shared-answers").json() == []                                                           # other faculty does not get it
    assert ac.post(f"/api/admin/qa-review/{cid}/reject", headers=ah).status_code == 200


def test_own_share_metric_counts_cache_versus_model(db, monkeypatch):
    a = make_user(db, phone="01280060199", role="admin"); u = make_user(db, phone="01280060200"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280060200"); ac, ah = login("01280060199")
    _ask(c, h, lec); _ask(c, h, lec, rid="b"); _ask(c, h, lec, rid="c")
    m = ac.get("/api/admin/own-share").json()
    assert m == {"own": 2, "model": 1, "share": 0.667}
    assert "question" not in json.dumps(m)                                                                       # counts only


def test_an_answer_that_ends_by_announcing_a_list_is_never_accepted_or_cached(db, monkeypatch):
    from app.orchestration.study import looks_incomplete
    for bad in ("تتم العملية عبر ثلاث خطوات أساسية:", "الخطوات هي：", "الخطوات...", "", "   "):
        assert looks_incomplete(bad)
    assert not looks_incomplete("الزورب وحدة قياس. [1]")
    u = make_user(db, phone="01280060199"); lec = ready_lecture(db, u)
    cut = {"answer": "تتم عملية تكوين البول عبر ثلاث خطوات أساسية منظمة:", "cites": [1], "supported": True}
    p = FakeProvider(json.dumps(cut, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280060199")
    r = _ask(c, h, lec).json()
    assert r["abstained"] is True and "خطوات" not in r["content"]                  # not shown as an answer
    assert db.scalar(select(QaCache).where(QaCache.lecture_id == lec.id)) is None   # and nothing stored for later
    from app.learning import qa_cache
    assert qa_cache.store(db, lec.id, "k-incomplete", "q", "الخطوات:", [1]) is None
    assert qa_cache.store(db, lec.id, "k-complete", "q", "الخطوات: أولا كذا ثم كذا. [1]", [1]) is not None
