"""Rate limits live on the account, and an abusive account is locked on its own.

The rule that matters: one misbehaving account can never lock everybody else. Every lock writes one row for
one id, and these tests check the neighbours stay untouched.
"""
from __future__ import annotations
from sqlalchemy import func, select

from app.core import abuse
from app.core.settings_store import set_setting
from app.models import AuditLog, RateEvent, User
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
    u = make_user(db, phone="01055555555")
    for _ in range(abuse.STRIKE_LIMIT):
        assert abuse.strike(db, u.id, "ask") is False
        db.commit()
    assert db.get(User, u.id).status != "locked"
    assert abuse.strike(db, u.id, "ask") is True
    db.commit()
    assert db.get(User, u.id).status == "locked"


def test_a_locked_account_is_not_locked_twice(db):
    u = make_user(db, phone="01066666666")
    for _ in range(abuse.STRIKE_LIMIT + 1):
        abuse.strike(db, u.id, "ask")
        db.commit()
    assert abuse.strike(db, u.id, "ask") is False
    db.commit()
    assert db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "account_auto_locked")) == 1


def test_an_admin_is_never_locked_by_the_abuse_rule(db):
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
