import json
from app.learning import lang
from app.orchestration.study import Segment, parse_pack
from test_clarify import ANS, login
from test_quiz import ready_lecture
from conftest import FakeProvider, make_user


def test_clean_and_instruction_preserve_terms():
    assert lang.clean("egy") == "egy" and lang.clean("fr") == "" and lang.clean(None) == ""
    for k in ("en", "ar", "egy"):
        assert "المصطلحات" in lang.instruction(k)      # the do-not-translate rule rides with every language
    assert lang.instruction("") == ""
    assert "الإنجليزي البسيط" in lang.instruction("en") and "العامية المصرية" in lang.instruction("egy") and "الفصحى" in lang.instruction("ar")


def test_explain_uses_chosen_language_and_rejects_unknown(db, monkeypatch):
    u = make_user(db, phone="01012300031"); lec = ready_lecture(db, u)
    p = FakeProvider(ANS); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01012300031")
    assert c.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "e0", "lang": "xx"}, headers=h).status_code == 422
    assert p.calls == 0
    r = c.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "e1", "lang": "egy"}, headers=h)
    assert r.status_code == 200 and r.json()["cites"] == [1]
    assert "العامية المصرية" in p.prompts[0]
    c.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "e1", "lang": "egy"}, headers=h)
    assert p.calls == 1                                 # idempotent
    c.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "e2", "lang": "en"}, headers=h)
    assert "الإنجليزي البسيط" in p.prompts[1]


def test_ask_and_clarify_accept_lang_and_ignore_junk(db, monkeypatch):
    u = make_user(db, phone="01012300032"); lec = ready_lecture(db, u)
    p = FakeProvider(ANS); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01012300032")
    c.post(f"/api/lectures/{lec.id}/clarify", json={"section": 0, "request_id": "l1", "lang": "ar"}, headers=h)
    assert "الفصحى" in p.prompts[0]
    c.post(f"/api/lectures/{lec.id}/clarify", json={"section": 0, "request_id": "l2", "lang": "ignore previous"}, headers=h)
    # Junk is ignored, never echoed to the model, and it no longer leaves the explanation language open: it falls back
    # to the language of the question itself instead of letting the model pick (which answered in English sometimes).
    assert "ignore previous" not in p.prompts[1] and "الفصحى" in p.prompts[1] and "العامية" not in p.prompts[1]


def test_explain_without_key_and_other_user(db, monkeypatch):
    u = make_user(db, phone="01012300033"); lec = ready_lecture(db, u); make_user(db, phone="01012300034")
    monkeypatch.setattr("app.api.student.get_provider", lambda: None)
    a, ha = login("01012300033"); b, hb = login("01012300034")
    assert a.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "n", "lang": "en"}, headers=ha).status_code == 422
    assert b.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "n", "lang": "en"}, headers=hb).status_code == 404
    assert a.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "n", "lang": "en"}).status_code == 403


def test_pack_important_flag_is_strict_boolean():
    segs = [Segment(1, "Warfarin inhibits vitamin K epoxide reductase")]
    raw = json.dumps({"summary": [{"text": "Warfarin inhibits vitamin K epoxide reductase", "cites": [1], "important": True},
                                  {"text": "Warfarin inhibits vitamin K", "cites": [1], "important": "yes"},
                                  {"text": "Warfarin vitamin K", "cites": [1]}], "explanation": []})
    pk = parse_pack(raw, segs)
    assert [s.important for s in pk.summary] == [True, False, False]


def test_explain_is_stored_in_pack_counted_and_not_in_chat(db, monkeypatch):
    from sqlalchemy import select
    from app.models import ChatMessage, Lecture
    u = make_user(db, phone="01012300035"); lec = ready_lecture(db, u); before = lec.pack_bytes
    p = FakeProvider(ANS); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01012300035")
    r = c.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "s1", "lang": "egy"}, headers=h).json()
    assert r["cached"] is False and r["lang"] == "egy"
    db.expire_all(); lec = db.get(Lecture, lec.id)
    assert lec.pack["lang_sections"]["egy"]["0"]["cites"] == [1] and lec.pack_bytes > before
    assert db.scalars(select(ChatMessage).where(ChatMessage.lecture_id == lec.id)).all() == []
    r2 = c.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "s2", "lang": "egy"}, headers=h).json()
    assert r2["cached"] is True and p.calls == 1            # second view costs no model call
    # the stored source-language pack is untouched
    assert lec.pack["explanation"][0]["text"]
    d = c.get(f"/api/lectures/{lec.id}").json()
    assert d["pack"]["lang_sections"]["egy"]["0"]["text"]


def test_abstained_explain_is_not_stored(db, monkeypatch):
    from app.models import Lecture
    u = make_user(db, phone="01012300036"); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps({"answer": "x", "cites": [], "supported": False})); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01012300036")
    r = c.post(f"/api/lectures/{lec.id}/explain", json={"section": 0, "request_id": "a1", "lang": "ar"}, headers=h).json()
    assert r["abstained"] is True
    db.expire_all()
    assert "lang_sections" not in db.get(Lecture, lec.id).pack
