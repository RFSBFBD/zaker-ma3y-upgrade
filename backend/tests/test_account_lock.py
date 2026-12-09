"""Rate limits live on the account, and an abusive account is locked on its own.

The rule that matters: one misbehaving account can never lock everybody else. Every lock writes one row for
one id, and these tests check the neighbours stay untouched.
"""
from __future__ import annotations
from sqlalchemy import func, select

from app.core import abuse
from app.core.settings_store import set_setting
from app.models import AuditLog, RateEvent, User
from app.access import service as access
from conftest import make_user
from test_library import login

WHATSAPP = "201055370118"


def ask(client, headers):
    return client.post("/api/lectures/999/ask", json={"question": "سؤال تجريبي", "request_id": "r1"}, headers=headers)


def fill_window(db, user_id, action="ask", n=30):
    """Fill the account's window directly: a refused request rolls back, so 404s would never fill it."""
    for _ in range(n):                       # the 30 per minute this account is allowed
        db.add(RateEvent(key=f"{action}:{user_id}"))
    db.commit()


def test_only_the_abusing_account_is_locked(db):
    set_setting(db, "whatsapp_number", WHATSAPP)
    db.commit()
    bad = make_user(db, phone="01011111111")
    good = make_user(db, phone="01022222222")
    c_bad, h_bad = login(bad.phone)
    c_good, h_good = login(good.phone)

    fill_window(db, bad.id)
    last = None
    for _ in range(abuse.STRIKE_LIMIT + 1):
        last = ask(c_bad, h_bad)
    assert last.status_code == 422
    assert WHATSAPP in str(last.json()), "the locked student must see a number to reach"

    db.expire_all()
    assert db.get(User, bad.id).status == "locked"
    assert db.get(User, good.id).status != "locked", "an unrelated account must never be locked"
    assert ask(c_good, h_good).status_code == 404, "the other student keeps working (no lecture => 404, not a lock)"
    rows = list(db.scalars(select(AuditLog).where(AuditLog.action == "account_auto_locked")))
    assert len(rows) == 1 and rows[0].detail["user_id"] == bad.id


def test_the_limit_key_is_the_account_not_the_address(db):
    """Two students behind one address each get their own budget."""
    a = make_user(db, phone="01033333333")
    b = make_user(db, phone="01044444444")
    c_a, h_a = login(a.phone)
    c_b, h_b = login(b.phone)
    fill_window(db, a.id)
    assert ask(c_a, h_a).status_code == 429
    assert ask(c_b, h_b).status_code == 404          # untouched by the other account's exhausted window
    keys = {r.key for r in db.scalars(select(RateEvent))}
    assert f"ask:{a.id}" in keys, "the window is kept per account id"


def test_five_strikes_are_tolerated_and_the_sixth_locks(db):
    set_setting(db, "whatsapp_number", WHATSAPP)
    db.commit()
    u = make_user(db, phone="01055555555")
    for _ in range(abuse.STRIKE_LIMIT):
        assert abuse.strike(db, u.id, "ask") is False
        db.commit()
    assert db.get(User, u.id).status != "locked"
    assert abuse.strike(db, u.id, "ask") is True
    db.commit()
    assert db.get(User, u.id).status == "locked"


def test_a_locked_account_is_not_locked_twice(db):
    set_setting(db, "whatsapp_number", WHATSAPP)
    db.commit()
    u = make_user(db, phone="01066666666")
    for _ in range(abuse.STRIKE_LIMIT + 1):
        abuse.strike(db, u.id, "ask")
        db.commit()
    assert abuse.strike(db, u.id, "ask") is False
    db.commit()
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "account_auto_locked")) == 1


def test_an_admin_is_never_locked_by_the_abuse_rule(db):
    set_setting(db, "whatsapp_number", WHATSAPP)
    db.commit()
    a = make_user(db, phone="01077777777", role="admin")
    for _ in range(abuse.STRIKE_LIMIT + 2):
        assert abuse.strike(db, a.id, "ask") is False
        db.commit()
    assert db.get(User, a.id).status != "locked"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "account_auto_locked")) == 0


def test_admin_overview_lists_the_accounts_it_locked(db):
    set_setting(db, "whatsapp_number", WHATSAPP)
    admin = make_user(db, phone="01088888888", role="admin")
    u = make_user(db, phone="01099999999")
    for _ in range(abuse.STRIKE_LIMIT + 1):
        abuse.strike(db, u.id, "ask")
        db.commit()
    c, h = login(admin.phone)
    body = c.get("/api/admin/overview", headers=h).json()
    assert body["auto_locks_today"]["total"] == 1
    assert body["auto_locks_today"]["user_ids"] == [u.id]


def test_without_a_whatsapp_number_the_account_is_not_locked(db):
    """A lock with no number to call is a dead end, so the strikes are recorded and the admin is told instead."""
    from app.models import Notification
    admin = make_user(db, phone="01111111111", role="admin")
    u = make_user(db, phone="01122222222")
    for _ in range(abuse.STRIKE_LIMIT + 3):
        assert abuse.strike(db, u.id, "ask") is False
        db.commit()
    db.expire_all()
    assert db.get(User, u.id).status != "locked"
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "account_auto_locked")) == 0
    pending = list(db.scalars(select(AuditLog).where(AuditLog.action == "account_lock_pending")))
    assert len(pending) == 1 and pending[0].detail["user_id"] == u.id
    notes = list(db.scalars(select(Notification).where(Notification.user_id == admin.id)))
    assert len(notes) == 1 and str(u.id) in notes[0].text


def test_the_lock_starts_working_once_the_number_is_set(db):
    u = make_user(db, phone="01133333333")
    for _ in range(abuse.STRIKE_LIMIT + 1):
        abuse.strike(db, u.id, "ask")
        db.commit()
    assert db.get(User, u.id).status != "locked"          # no number yet: no lock
    set_setting(db, "whatsapp_number", WHATSAPP)
    db.commit()
    assert abuse.strike(db, u.id, "ask") is True          # the next strike locks it now that a number exists
    db.commit()
    assert db.get(User, u.id).status == "locked"


def test_the_automatic_lock_says_it_was_automatic(db):
    """The student reads «محاولات متكررة», not «من الإدارة»: the admin did not make this decision."""
    set_setting(db, "whatsapp_number", WHATSAPP)
    db.commit()
    u = make_user(db, phone="01144444444")
    for _ in range(abuse.STRIKE_LIMIT + 1):
        abuse.strike(db, u.id, "ask")
        db.commit()
    fresh = db.get(User, u.id)
    assert fresh.status == "locked" and fresh.locked_reason == "abuse"
    assert access.get_access(db, fresh).reason == "abuse"


def test_an_admin_lock_is_told_as_an_admin_lock(db):
    u = make_user(db, phone="01155555555")
    access.lock(db, u)
    db.commit()
    assert db.get(User, u.id).locked_reason == "admin"
    assert access.get_access(db, u).reason == "admin"


def test_opening_an_account_clears_the_reason(db):
    u = make_user(db, phone="01166666666")
    access.lock(db, u, "abuse")
    access.activate(db, u, 30)
    db.commit()
    assert db.get(User, u.id).locked_reason is None
