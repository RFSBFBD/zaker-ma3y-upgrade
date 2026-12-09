"""The money caps are on by default and the admin can see them working.

2026-12-09: the balance reached zero and every model call came back 402. The gate existed, but both caps were 0 (off),
so nothing stopped the spend and no alert could fire. These tests pin the defaults and the alert.
"""
from sqlalchemy import select

from app.core.config import DEFAULT_SETTINGS
from app.core.settings_store import get_num
from app.models import LedgerEntry
from app.orchestration import budget
from conftest import make_user


def test_both_money_caps_are_on_by_default(db):
    assert get_num(db, "daily_global_budget_usd") == 2.0
    assert get_num(db, "user_daily_budget_usd") == 0.10
    assert DEFAULT_SETTINGS["daily_global_budget_usd"] == "2.0"
    assert DEFAULT_SETTINGS["user_daily_budget_usd"] == "0.10"


def test_the_default_caps_stop_a_runaway_but_not_a_student(db):
    """A real question costs about 0.0002 USD: hundreds fit under the student cap, a runaway loop does not."""
    from app.core.settings_store import set_setting
    set_setting(db, "ai_daily_calls_per_student", "0")   # this test is about the money cap, not the call-count cap
    db.commit()
    u = make_user(db)
    for i in range(50):                                   # 50 questions = about 0.01 USD: still inside the cap
        assert budget.reserve(db, u, "question", 1, 0.0002, f"q{i}").ok
    over = budget.reserve(db, u, "question", 1, 0.095, "over")            # 0.01 + 0.095 crosses 0.10
    assert not over.ok and over.reason == "daily_user"


def test_a_refused_money_cap_is_recorded_for_the_admin(db):
    u = make_user(db)
    assert budget.reserve(db, u, "question", 1, 0.5, "big").reason == "daily_user"
    from app.core.db import new_session
    from app.models import AuditLog
    s = new_session()
    try:
        rows = s.scalars(select(AuditLog).where(AuditLog.action == "ai_cap_rejected")).all()
        assert any((r.detail or {}).get("reason") == "daily_user" for r in rows)
    finally:
        s.close()


def test_the_default_provider_is_the_free_tier():
    from app.core.config import Settings
    assert Settings.model_fields["ai_provider"].default == "cloudflare"


def test_a_zero_cap_refuses_a_paid_estimate_and_lets_a_free_one_through(db):
    from app.core.settings_store import set_setting
    from app.orchestration import budget
    u = make_user(db)
    set_setting(db, "daily_global_budget_usd", "0")
    set_setting(db, "user_daily_budget_usd", "10")
    db.commit()
    paid = budget.reserve(db, u, "question", 1, 0.001, "zero-cap-paid-unit")
    assert not paid.ok and paid.reason == "daily_global"
    free = budget.reserve(db, u, "question", 1, 0.0, "zero-cap-free-unit")
    assert free.ok, "a call that costs no money must pass a 0 cap"
