from datetime import datetime, timedelta, timezone
import pytest
from sqlalchemy import select
from app.learning import mastery
from app.lectures import storage
from app.models import Lecture, Mastery, Subject
from conftest import GOOD_PACK, LECTURE, make_user


def mk(db, u):
    s = Subject(user_id=u.id, name="m"); db.add(s); db.flush()
    l = Lecture(user_id=u.id, subject_id=s.id, title="t", source="text", status="ready", transcript=LECTURE, pack=GOOD_PACK)
    db.add(l); db.commit(); return l


def test_leitner_moves_up_and_resets_on_error(db):
    u = make_user(db); l = mk(db, u); t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    m = mastery.record(db, u.id, l, "الزورب", True, t0)
    assert m.box == 1 and m.due_at == t0 + timedelta(days=1)
    m = mastery.record(db, u.id, l, "الزورب", True, t0)
    assert m.box == 2 and m.due_at == t0 + timedelta(days=3)
    m = mastery.record(db, u.id, l, "الزورب", False, t0)
    assert m.box == 0 and m.wrong == 1 and m.due_at == t0


def test_unknown_concept_and_other_tenant_rejected(db):
    u = make_user(db); o = make_user(db, phone="01133334444"); l = mk(db, u)
    with pytest.raises(ValueError):
        mastery.record(db, u.id, l, "made up", True)
    with pytest.raises(ValueError):
        mastery.record(db, o.id, l, "الزورب", True)


def test_progress_orders_due_weakest_first_and_counts_mastered(db):
    u = make_user(db); l = mk(db, u); t0 = datetime(2026, 1, 1, tzinfo=timezone.utc)
    for _ in range(3): mastery.record(db, u.id, l, "الزورب", True, t0)
    p = mastery.progress(db, u.id, l, t0 + timedelta(days=1))
    assert p["total"] == 2 and p["mastered"] == 1 and p["items"][0]["concept"] == "اللمعان"


def test_delete_lecture_removes_mastery(db):
    u = make_user(db); l = mk(db, u)
    mastery.record(db, u.id, l, "الزورب", True); db.commit()
    assert storage.delete_lecture(db, u, l.id); db.commit()
    assert db.scalars(select(Mastery)).all() == []
