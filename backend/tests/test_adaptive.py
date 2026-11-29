import json
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.learning import adaptive, intent
from app.main import app
from app.models import Mastery
from app.orchestration.agent import run_goal
from test_quiz import GOOD_QUIZ, ready_lecture
from conftest import FakeProvider, GOOD_PACK, make_user


@pytest.mark.parametrize("q,expected", [
    ("اختبرني في الدرس", "quiz_me"), ("ممكن تختبرني؟", "quiz_me"), ("quiz me please", "quiz_me"),
    ("ايه الفرق بين الزورب واللمعان؟", "compare"), ("قارن بين الاتنين", "compare"),
    ("مش فاهم الزورب", "simplify"), ("بسّطلي الفكرة", "simplify"),
    ("اديني مثال", "example"), ("لخّص المحاضرة", "summarize"),
    ("اشرح الزورب", "explain"), ("ليه الجهاز بيسجل كل دقيقة", "explain"),
    ("يعني ايه زورب", "define"), ("ازاي احفظ الوحدات", "memorize"),
    ("المريض بيعمل ايه", "clinical"),
    ("الجهاز الأزرق", "ask"), ("", "ask"),
])
def test_intent_rules(q, expected):
    assert intent.classify(q) == expected


def test_intent_ignores_diacritics_and_alef_variants():
    assert intent.classify("اُخْتَبِرْنِي") == "quiz_me"
    assert intent.classify("إشرح") == "explain"


@pytest.mark.parametrize("box,wrong,right,level", [(0, 0, 0, "foundation"), (1, 0, 3, "foundation"), (2, 3, 1, "foundation"),
                                                   (2, 0, 2, "application"), (3, 0, 4, "challenge"), (4, 1, 9, "challenge")])
def test_level_for(box, wrong, right, level):
    assert adaptive.level_for(box, wrong, right) == level


def test_next_concept_prefers_due_weakest_and_says_why():
    items = [{"concept": "أ", "box": 0, "seen": True, "due": True, "right": 0, "wrong": 2}, {"concept": "ب", "box": 4, "seen": True, "due": False, "right": 5, "wrong": 0}]
    n = adaptive.next_concept(items)
    assert n["concept"] == "أ" and n["reason"] == "missed_recently" and n["level"] == "foundation"
    assert adaptive.next_concept([items[1]])["reason"] == "all_caught_up"
    assert adaptive.next_concept([]) is None
    assert adaptive.next_concept([{"concept": "ج", "box": 0, "seen": False, "due": True, "right": 0, "wrong": 0}])["reason"] == "never_seen"


def test_prompt_carries_intent_style_and_difficulty(db):
    u = make_user(db); lec = ready_lecture(db, u)
    p = FakeProvider(json.dumps(GOOD_QUIZ, ensure_ascii=False))
    run_goal(db, p, u, "quiz", "qa1", lec.id, {"concept": "الزورب", "level": "challenge"})
    assert adaptive.LEVEL_TEXT["challenge"] in p.prompts[0]
    a = FakeProvider(json.dumps({"answer": "الزورب بيتحسب من عدد اللمعان في الثانية", "cites": [2], "supported": True}, ensure_ascii=False))
    run_goal(db, a, u, "answer", "qa2", lec.id, {"question": "مش فاهم الزورب بيتحسب ازاي", "intent": "simplify"})
    assert intent.STYLE["simplify"] in a.prompts[0]


def _login(phone):
    c = TestClient(app)
    me = c.post("/api/auth/login", json={"phone": phone, "password": "password123"}).json()
    return c, {"x-csrf-token": me["csrf"]}


def test_quiz_me_routes_to_weakest_concept_without_a_model_call(db, monkeypatch):
    u = make_user(db, phone="01012300011"); lec = ready_lecture(db, u)
    called = []
    monkeypatch.setattr("app.api.student.run_goal", lambda *a, **k: called.append(1))
    c, h = _login("01012300011")
    r = c.post(f"/api/lectures/{lec.id}/ask", json={"question": "اختبرني", "request_id": "r1"}, headers=h).json()
    assert r["action"] == "quiz" and r["intent"] == "quiz_me" and r["concept"] in [n["label"] for n in GOOD_PACK["map"]["nodes"]] and not called


def test_next_endpoint_and_difficulty_rises_with_mastery(db):
    u = make_user(db, phone="01012300012"); lec = ready_lecture(db, u)
    c, h = _login("01012300012")
    n = c.get(f"/api/lectures/{lec.id}/next", headers=h).json()["next"]
    assert n["reason"] == "never_seen" and n["level"] == "foundation"
    for _ in range(3):
        c.post(f"/api/lectures/{lec.id}/progress", json={"concept": n["concept"], "correct": True}, headers=h)
    db.expire_all()
    m = db.scalar(select(Mastery).where(Mastery.concept == n["concept"]))
    assert adaptive.level_for(m.box, m.wrong, m.right) == "challenge"


def test_next_endpoint_is_tenant_isolated(db):
    u = make_user(db, phone="01012300013"); lec = ready_lecture(db, u)
    make_user(db, phone="01012300014")
    c, h = _login("01012300014")
    assert c.get(f"/api/lectures/{lec.id}/next", headers=h).status_code == 404


def test_illustrations_report_unavailable_honestly_and_never_generate(db):
    u = make_user(db, phone="01012300021"); lec = ready_lecture(db, u)
    c, h = _login("01012300021")
    me = c.get("/api/me").json()
    assert me["capabilities"] == {"ai": False, "illustrations": False, "push": True}
    r = c.post(f"/api/lectures/{lec.id}/illustration", json={"concept": "الزورب"}, headers=h)
    assert r.status_code == 503 and r.json()["detail"]["code"] == "illustrations_unavailable"
    make_user(db, phone="01012300022")
    c2, h2 = _login("01012300022")
    assert c2.post(f"/api/lectures/{lec.id}/illustration", json={"concept": "x"}, headers=h2).status_code == 404
