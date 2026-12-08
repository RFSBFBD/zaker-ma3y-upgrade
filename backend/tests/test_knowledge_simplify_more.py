"""«بسّطها أكتر»: a simpler answer over the same references, and a chip only where the reference really says the term."""
from __future__ import annotations

import json

from app.knowledge import simplify
from app.knowledge.grounding import Checked, Ref
from app.models import ChatMessage
from conftest import FakeProvider, make_user
from test_knowledge_api import GOOD, ask_sourced, published
from test_library import login
from test_quiz import ready_lecture

SIMPLER = {"sentences": [{"text": "الصمام المترالي بين الأذين الأيسر والبطين الأيسر", "refs": ["K1"]},
                         {"text": "وظيفته إنه يمنع رجوع الدم من البطين للأذين", "refs": ["K1"]}], "abstain": False}
INVENTED = {"sentences": [{"text": "الصمام المترالي بيتصلح في 95% من الحالات", "refs": ["K1"]}], "abstain": False}


def _asked(db, monkeypatch, phone_a="01280090312", phone_s="01280090311"):
    u = make_user(db, phone=phone_s); lec = ready_lecture(db, u)
    make_user(db, phone=phone_a, role="admin", faculty="pharmacy")
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: FakeProvider(json.dumps(GOOD, ensure_ascii=False)))
    ac, ah = login(phone_a); sc, sh = login(phone_s)
    published(ac, ah)
    r = ask_sourced(sc, sh, lec)
    assert r.status_code == 200, r.text
    assert r.json()["abstained"] is False
    return lec, sc, sh, r.json()["id"]


def test_simplify_reuses_the_same_reference_and_adds_one_answer(db, monkeypatch):
    lec, sc, sh, mid = _asked(db, monkeypatch)
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: FakeProvider(json.dumps(SIMPLER, ensure_ascii=False)))
    s = sc.post(f"/api/lectures/{lec.id}/messages/{mid}/simplify", headers=sh)
    assert s.status_code == 200, s.text
    body = s.json()
    assert body["abstained"] is False and len(body["sentences"]) == 2
    assert [x["kind"] for x in body["sources"]] == ["source"]      # the same library chunk, not a new search
    roles = [m.role for m in db.query(ChatMessage).filter(ChatMessage.lecture_id == lec.id).order_by(ChatMessage.id)]
    assert roles == ["user", "assistant", "assistant"]              # no second question in the chat


def test_an_invented_simplification_abstains_and_saves_nothing(db, monkeypatch):
    lec, sc, sh, mid = _asked(db, monkeypatch, "01280090322", "01280090321")
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: FakeProvider(json.dumps(INVENTED, ensure_ascii=False)))
    s = sc.post(f"/api/lectures/{lec.id}/messages/{mid}/simplify", headers=sh)
    assert s.status_code == 200, s.text
    assert s.json()["abstained"] is True and s.json()["sentences"] == []
    assert db.query(ChatMessage).filter(ChatMessage.lecture_id == lec.id).count() == 2


def test_a_term_chip_carries_the_reference_sentence_behind_it():
    ref = Ref(label="K1", kind="source", text="The mitral valve sits between the left atrium and the left ventricle. "
                                              "It stops blood flowing back.", title="Heart valves")
    checked = [Checked(text="الصمام المترالي mitral valve بين الأذين والبطين", refs=[ref], support=0.9)]
    out = simplify.terms_in(checked, {"K1": 1})
    assert out and out[0]["term"].lower() == "mitral valve"
    assert "left atrium" in out[0]["sentence"] and out[0]["ref"] == 1


def test_a_word_the_reference_does_not_contain_gets_no_chip():
    ref = Ref(label="K1", kind="source", text="الصمام المترالي بين الأذين الأيسر والبطين الأيسر.", title="تشريح")
    checked = [Checked(text="الصمام المترالي aortic valve بين الأذين والبطين", refs=[ref], support=0.8)]
    assert simplify.terms_in(checked, {"K1": 1}) == []
