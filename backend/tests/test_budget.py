import threading
from datetime import timedelta
from sqlalchemy import select
from app.access import service as access
from app.core import db as dbm
from app.core.settings_store import set_setting
from app.models import LedgerEntry, User
from app.orchestration import budget
from conftest import make_user


def test_per_recording_and_total_trial_caps(db):
    u = make_user(db)
    assert budget.reserve(db, u, "recording", 61, 0.01, "a").reason == "per_recording_cap"
    for i in range(3):
        assert budget.reserve(db, u, "recording", 60, 0.01, f"r{i}").ok
    assert budget.reserve(db, u, "recording", 1, 0.01, "r9").reason == "recording_cap"
    budget.release(db, 1)  # releasing one gives the minutes back
    assert budget.reserve(db, u, "recording", 30, 0.01, "r10").ok


def test_idempotent_reservation_does_not_double_charge(db):
    u = make_user(db)
    a = budget.reserve(db, u, "process", 0, 0.5, "same")
    b = budget.reserve(db, u, "process", 0, 0.5, "same")
    assert a.ok and b.ok and b.duplicate and a.id == b.id
    assert len(db.scalars(select(LedgerEntry)).all()) == 1


def test_user_and_global_daily_caps(db):
    u1, u2 = make_user(db), make_user(db, phone="01099999999")
    set_setting(db, "user_daily_budget_usd", "0.3")
    set_setting(db, "daily_global_budget_usd", "0.5")
    db.commit()
    assert budget.reserve(db, u1, "process", 0, 0.2, "a").ok
    assert budget.reserve(db, u1, "process", 0, 0.2, "b").reason == "daily_user"
    assert budget.reserve(db, u2, "process", 0, 0.2, "c").ok
    assert budget.reserve(db, u2, "process", 0, 0.2, "d").reason == "daily_global"


def test_locked_user_cannot_reserve(db):
    u = make_user(db)
    access.lock(db, u)
    assert budget.reserve(db, u, "process", 0, 0.01, "a").reason == "locked"
    u.status = "trial"
    u.trial_started_at -= timedelta(days=4)
    assert budget.reserve(db, u, "process", 0, 0.01, "b").reason == "locked"


def test_concurrent_requests_cannot_exceed_the_cap(db, pg_url):
    u = make_user(db)
    set_setting(db, "daily_global_budget_usd", "1.0")
    set_setting(db, "user_daily_budget_usd", "1.0")
    db.commit()
    results = []

    def worker(i):
        s = dbm.new_session()
        try:
            user = s.get(User, u.id)
            r = budget.reserve(s, user, "process", 0, 0.4, f"c{i}")
            s.commit()
            results.append(r.ok)
        finally:
            s.close()

    ts = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum(results) == 2  # 0.4 + 0.4 fits in 1.0, a third does not
    db.expire_all()
    assert sum(e.cost_usd for e in db.scalars(select(LedgerEntry))) <= 1.0


def test_free_plan_question_cap_defaults_to_50_and_paid_plan_is_not_capped(db):
    u = make_user(db)
    for i in range(50):
        assert budget.reserve(db, u, "question", 1, 0.0001, f"dq{i}").ok
    assert budget.reserve(db, u, "question", 1, 0.0001, "dq50").reason == "question_cap"
    paid = make_user(db, phone="01012345679")
    access.activate(db, paid, 30)
    db.commit()
    for i in range(55):
        assert budget.reserve(db, paid, "question", 1, 0.0001, f"pq{i}").ok


def test_trial_question_cap_counts_only_live_entries(db):
    u = make_user(db)
    set_setting(db, "trial_chat_questions", "1")
    db.commit()
    a = budget.reserve(db, u, "question", 1, 0.001, "q1")
    assert budget.reserve(db, u, "question", 1, 0.001, "q2").reason == "question_cap"
    budget.release(db, a.id)
    assert budget.reserve(db, u, "question", 1, 0.001, "q3").ok
