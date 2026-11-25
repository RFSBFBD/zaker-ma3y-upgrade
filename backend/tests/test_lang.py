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
    assert "الفصحى" not in p.prompts[1] and "العامية" not in p.prompts[1]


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
