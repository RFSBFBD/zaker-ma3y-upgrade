from __future__ import annotations
import json
from sqlalchemy import select

from app.models import ChatMessage, ChatThread
from conftest import FakeProvider, make_user
from test_library import login
from test_quiz import ready_lecture

ANS = {"answer": "الزورب هو وحدة قياس الكتلة الخيالية [1]", "cites": [1], "supported": True}
Q = "ما هي وحدة قياس الكتلة الخيالية؟"


def ask(c, h, lec, q=Q, rid="r1"):
    return c.post(f"/api/lectures/{lec.id}/ask", json={"question": q, "request_id": rid}, headers=h)


def test_new_named_chat_gets_new_messages_default_keeps_old_and_switching_works(db, monkeypatch):
    u = make_user(db, phone="01280070111"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280070111")
    ask(c, h, lec)                                                            # lands in the default chat
    ls = c.get(f"/api/lectures/{lec.id}/chats").json()
    assert ls["active"] == 0 and ls["chats"][0]["count"] == 2
    r = c.post(f"/api/lectures/{lec.id}/chats", json={"title": "  مراجعة   الفاينل "}, headers=h); assert r.status_code == 201
    ls = r.json(); tid = ls["chats"][1]["id"]
    assert ls["active"] == tid and ls["chats"][1]["title"] == "مراجعة الفاينل" and ls["chats"][1]["count"] == 0
    assert c.get(f"/api/lectures/{lec.id}").json()["chat"] == []              # the open chat is the new, empty one
    ask(c, h, lec, rid="r2")                                                  # same question again: served from the stored answer, recorded in the NEW chat
    assert len(c.get(f"/api/lectures/{lec.id}/chats/{tid}/messages").json()["chat"]) == 2
    assert len(c.get(f"/api/lectures/{lec.id}/chats/0/messages").json()["chat"]) == 2
    assert c.put(f"/api/lectures/{lec.id}/chats/0/activate", headers=h).json()["active"] == 0
    assert len(c.get(f"/api/lectures/{lec.id}").json()["chat"]) == 2
    assert c.patch(f"/api/lectures/{lec.id}/chats/{tid}", json={"title": "فاينل"}, headers=h).json()["chats"][1]["title"] == "فاينل"
    assert c.patch(f"/api/lectures/{lec.id}/chats/0", json={"title": "x"}, headers=h).status_code == 409
    assert c.post(f"/api/lectures/{lec.id}/chats", json={"title": "   "}, headers=h).status_code == 422
    assert c.post(f"/api/lectures/{lec.id}/chats", json={"title": "x" * 81}, headers=h).status_code == 422


def test_delete_chat_removes_its_messages_resets_active_and_default_is_only_cleared(db, monkeypatch):
    u = make_user(db, phone="01280070122"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280070122")
    ask(c, h, lec)
    tid = c.post(f"/api/lectures/{lec.id}/chats", json={"title": "ب"}, headers=h).json()["active"]
    ask(c, h, lec, rid="r2")
    after = c.delete(f"/api/lectures/{lec.id}/chats/{tid}", headers=h).json()
    assert after["active"] == 0 and len(after["chats"]) == 1 and after["chats"][0]["count"] == 2      # default chat untouched
    assert db.scalar(select(ChatThread).where(ChatThread.id == tid)) is None
    assert db.scalars(select(ChatMessage).where(ChatMessage.thread_id == tid)).all() == []
    assert c.delete(f"/api/lectures/{lec.id}/chats/0", headers=h).json()["chats"][0]["count"] == 0     # default: cleared, still there
    assert c.delete(f"/api/lectures/{lec.id}/chats/{tid}", headers=h).status_code == 404


def test_chats_are_private_to_the_student_and_admin_has_no_route_to_them(db, monkeypatch):
    u = make_user(db, phone="01280070133"); lec = ready_lecture(db, u); o = make_user(db, phone="01280070144"); adm = make_user(db, phone="01280070155", role="admin")
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280070133"); co, ho = login("01280070144"); ca, ha = login("01280070155")
    ask(c, h, lec); tid = c.post(f"/api/lectures/{lec.id}/chats", json={"title": "سري"}, headers=h).json()["active"]
    for cl, hd in ((co, ho), (ca, ha)):                                          # another student, and an admin
        assert cl.get(f"/api/lectures/{lec.id}/chats").status_code == 404
        assert cl.post(f"/api/lectures/{lec.id}/chats", json={"title": "x"}, headers=hd).status_code == 404
        assert cl.get(f"/api/lectures/{lec.id}/chats/{tid}/export").status_code == 404
        assert cl.get(f"/api/lectures/{lec.id}/chats/{tid}/messages").status_code == 404
        assert cl.delete(f"/api/lectures/{lec.id}/chats/{tid}", headers=hd).status_code == 404
    # a chat id from another lecture of mine is not usable through this lecture
    lec2 = ready_lecture(db, u)
    assert c.get(f"/api/lectures/{lec2.id}/chats/{tid}/messages").status_code == 404
    assert db.get(ChatThread, tid) is not None


def test_export_is_one_markdown_file_with_citations_and_labels(db, monkeypatch):
    u = make_user(db, phone="01280070166"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280070166")
    c.post(f"/api/lectures/{lec.id}/chats", json={"title": "فاينل / مراجعة"}, headers=h)
    ask(c, h, lec)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider("{}"))
    ask(c, h, lec, "من هو أول رئيس للولايات المتحدة الأمريكية؟", "r2")                      # one answered, one abstained
    tid = c.get(f"/api/lectures/{lec.id}/chats").json()["active"]
    r = c.get(f"/api/lectures/{lec.id}/chats/{tid}/export")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/markdown") and "attachment" in r.headers["content-disposition"]
    t = r.text
    assert t.startswith("# فاينل / مراجعة") and "**سؤال:** " + Q in t and "[1]" in t and "المحاضرة ماكانتش كفاية" in t
    assert t.count("**سؤال:**") == 2 and "/" not in r.headers["content-disposition"].split("filename*=")[1]
    assert c.get(f"/api/lectures/{lec.id}/chats/0/export").text.count("**سؤال:**") == 0      # the default chat holds none of these


def test_thumbs_and_cache_still_work_inside_a_named_chat(db, monkeypatch):
    u = make_user(db, phone="01280070177"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(ANS, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280070177")
    c.post(f"/api/lectures/{lec.id}/chats", json={"title": "ج"}, headers=h)
    mid = ask(c, h, lec).json()["id"]
    assert c.post(f"/api/messages/{mid}/feedback", json={"rating": "up"}, headers=h).status_code == 200
    ch = c.get(f"/api/lectures/{lec.id}").json()["chat"]
    assert [m["rating"] for m in ch if m["role"] == "assistant"] == ["up"]
