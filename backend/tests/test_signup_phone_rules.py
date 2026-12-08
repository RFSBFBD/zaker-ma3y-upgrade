"""Signup number rules, and the admin's WhatsApp number reaching the locked screens.

The signup form filters what can be typed, but the browser is not a trust boundary: every case here goes through the real
signup endpoint, so what is proved is what the server accepts. Egyptian mobiles only, letters never, and the normalized
form is what the database keeps.
"""
from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.core.settings_store import set_setting
from app.models import User

H = {"Origin": "http://testserver"}
BODY = {"name": "طالب", "password": "student-pass-123", "faculty_id": "dentistry", "level": 2, "stage": "basic"}


def _try_signup(phone: str):
    """Sign up through the API and return the response, so the assertion is about the server, not the form."""
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={**BODY, "phone": phone}, headers=H)
    return c, r


def test_a_letter_in_the_number_is_refused(db):
    for phone in ("010abc12345", "abc", "0101234567x", "+2010123456a8"):
        _, r = _try_signup(phone)
        assert r.status_code == 422, (phone, r.text)
    assert db.scalar(select(User).where(User.name == "طالب")) is None


def test_a_non_egyptian_number_is_refused(db):
    # A Saudi mobile, a US number, an Egyptian landline, and a mobile prefix Egypt does not issue (019).
    for phone in ("+966501234567", "+14155550123", "00966501234567", "0233456789", "01912345678"):
        _, r = _try_signup(phone)
        assert r.status_code == 422, (phone, r.text)


def test_the_egyptian_forms_are_accepted_and_stored_normalized(db):
    cases = {
        "+20 101 234 5678": "01012345678",
        "00201112345678": "01112345678",
        "201212345678": "01212345678",
        "٠١٥١٢٣٤٥٦٧٨": "01512345678",
    }
    for typed, stored in cases.items():
        _, r = _try_signup(typed)
        assert r.status_code == 202, (typed, r.text)
        db.expire_all()
        assert db.scalar(select(User).where(User.phone == stored)) is not None, (typed, stored)


def test_a_pending_student_gets_the_admin_whatsapp_number(db):
    """The locked screen shows the number in text, so the payload it reads must carry it."""
    set_setting(db, "require_phone_verification", "1")
    set_setting(db, "whatsapp_number", "201000000001")
    db.commit()
    c, r = _try_signup("01098765432")
    assert r.status_code == 202, r.text
    # 202 carries no session: the page signs in right after, and the locked screen reads this payload.
    lr = c.post("/api/auth/login", json={"phone": "01098765432", "password": BODY["password"]})
    assert lr.status_code == 200, lr.text
    body = lr.json()
    assert body["access"]["reason"] == "phone_unverified"
    assert body["whatsapp_number"] == "201000000001"
