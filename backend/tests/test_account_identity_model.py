"""Account identity groundwork: optional email, and Google links that belong to exactly one student.

These tests use the schema only, not a sign-in flow, because no flow reads the new columns or table yet. They are the
proof that adding them changes nothing for a student who signs up with a phone number today.
"""
from __future__ import annotations

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.identity.service import SignupInput, signup
from app.models import OAuthIdentity, User


def _user(db, phone: str) -> User:
    """Same shape as conftest.make_user, without depending on how the test package is imported."""
    u = signup(db, SignupInput(name="طالب تجريبي", phone=phone, password="password123", faculty_id="pharmacy",
                               faculty_other=None, level=2, stage="basic"))
    db.commit()
    return u


def test_a_student_still_signs_up_without_an_email(db):
    u = _user(db, "01011111111")
    assert u.email is None
    assert u.email_verified_at is None
    assert u.status == "trial"


def test_two_accounts_cannot_share_one_email(db):
    first = _user(db, "01022222222")
    second = _user(db, "01033333333")
    first.email = "student@example.com"
    db.commit()

    second.email = "student@example.com"
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_a_google_account_can_belong_to_one_student_only(db):
    first = _user(db, "01044444444")
    db.add(OAuthIdentity(user_id=first.id, provider="google", subject="google-sub-1", email="a@example.com",
                         email_verified=True))
    db.commit()

    second = _user(db, "01055555555")
    db.add(OAuthIdentity(user_id=second.id, provider="google", subject="google-sub-1", email="b@example.com"))
    with pytest.raises(IntegrityError):
        db.commit()
    db.rollback()


def test_the_same_subject_is_fine_for_a_different_provider(db):
    u = _user(db, "01066666666")
    db.add(OAuthIdentity(user_id=u.id, provider="google", subject="shared-sub"))
    db.add(OAuthIdentity(user_id=u.id, provider="another", subject="shared-sub"))
    db.commit()
    assert db.scalar(select(func.count()).select_from(OAuthIdentity).where(OAuthIdentity.user_id == u.id)) == 2


def test_google_links_are_deleted_with_the_account(db):
    u = _user(db, "01077777777")
    uid = u.id
    db.add(OAuthIdentity(user_id=uid, provider="google", subject="google-sub-9"))
    db.commit()

    db.delete(db.get(User, uid))
    db.commit()
    db.expire_all()

    assert db.scalar(select(func.count()).select_from(OAuthIdentity).where(OAuthIdentity.user_id == uid)) == 0
