from datetime import datetime, timedelta, timezone
import pytest
from app.access import service as access
from app.core.security import normalize_phone, rate_limit, verify_password, hash_password
from app.identity import service as ident
from app.models import Subject
from conftest import make_user


def test_phone_normalization():
    assert normalize_phone("+20 101 234 5678") == "01012345678"
    assert normalize_phone("٠١٠١٢٣٤٥٦٧٨") == "01012345678"
    assert normalize_phone("01912345678") is None
    assert normalize_phone("12345") is None


def test_password_hash_is_argon2id_and_verifies():
    h = hash_password("password123")
    assert h.startswith("$argon2id$")
    assert verify_password("password123", h)
    assert not verify_password("wrong-password", h)
    assert not verify_password("anything", None)


def test_signup_requires_academic_profile(db):
    bad = dict(name="أحمد", phone="01012345678", password="password123", faculty_id="pharmacy", faculty_other=None, level=2, stage="basic")
    for field, value in [("faculty_id", "law"), ("level", 9), ("stage", "x"), ("phone", "123"), ("password", "short")]:
        with pytest.raises(ident.SignupError):
            ident.signup(db, ident.SignupInput(**{**bad, field: value}))
    with pytest.raises(ident.SignupError):  # other-medical needs a typed faculty name
        ident.signup(db, ident.SignupInput(**{**bad, "faculty_id": "other-medical"}))
    u = ident.signup(db, ident.SignupInput(**{**bad, "faculty_id": "other-medical", "faculty_other": "التمريض"}))
    assert u.faculty_other == "التمريض"


def test_duplicate_phone_rejected(db):
    make_user(db)
    with pytest.raises(ident.SignupError):
        make_user(db)


def test_login_and_session_roundtrip(db):
    u = make_user(db)
    assert ident.authenticate(db, "01012345678", "wrong") is None
    assert ident.authenticate(db, "01099999999", "password123") is None
    assert ident.authenticate(db, "+201012345678", "password123").id == u.id
    s = ident.create_session(db, u)
    got = ident.resolve_session(db, s.token)
    assert got and got[0].id == u.id and got[1].csrf == s.csrf
    ident.destroy_session(db, s.token)
    assert ident.resolve_session(db, s.token) is None
    assert ident.resolve_session(db, None) is None


def test_rate_limit_blocks_after_max(db):
    assert [rate_limit(db, "login:x", 3, 60) for _ in range(4)] == [True, True, True, False]
    assert rate_limit(db, "login:other", 3, 60)


def test_trial_expires_after_three_days_then_locks_and_unlocks(db):
    u = make_user(db)
    t0 = u.trial_started_at
    a = access.get_access(db, u, t0 + timedelta(days=2, hours=23))
    assert a.state == "trial" and a.days_left == 1
    b = access.get_access(db, u, t0 + timedelta(days=3, seconds=1))
    assert b.state == "locked" and b.reason == "trial_ended"
    access.activate(db, u, 30, t0 + timedelta(days=4))
    assert access.get_access(db, u, t0 + timedelta(days=10)).state == "active"
    assert access.get_access(db, u, t0 + timedelta(days=40)).reason == "subscription_ended"
    access.lock(db, u)
    assert access.get_access(db, u).reason == "admin"


def test_trial_allows_one_subject_only(db):
    u = make_user(db)
    assert access.can_add_subject(db, u)
    db.add(Subject(user_id=u.id, name="مادة 1"))
    db.commit()
    assert not access.can_add_subject(db, u)
    access.activate(db, u, 30)
    assert access.can_add_subject(db, u)
