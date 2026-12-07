from __future__ import annotations
from fastapi.testclient import TestClient

from app.main import app
from app.orchestration import budget
from conftest import make_user


def login(phone):
    c = TestClient(app)
    me = c.post("/api/auth/login", json={"phone": phone, "password": "password123"}).json()
    return c, {"x-csrf-token": me["csrf"]}


def test_free_plan_question_limit_is_set_by_admin_and_enforced_on_server(db):
    make_user(db, phone="01200000121", role="admin")
    s = make_user(db, phone="01200000122")
    ac, ah = login("01200000121")
    sc, sh = login("01200000122")
    # a student cannot change the limit that applies to him
    assert sc.put("/api/admin/settings", json={"values": {"trial_chat_questions": "0"}}, headers=sh).status_code == 403
    # the admin sets the free-plan cap to one question
    assert ac.put("/api/admin/settings", json={"values": {"trial_chat_questions": "1"}}, headers=ah).status_code == 200
    db.commit()
    # the server refuses the second question of a free (trial) student, whatever the app shows
    assert budget.reserve(db, s, "question", 1, 0.001, "fp-q1").ok
    assert budget.reserve(db, s, "question", 1, 0.001, "fp-q2").reason == "question_cap"
