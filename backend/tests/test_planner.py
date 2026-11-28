from __future__ import annotations
from datetime import date, timedelta

from sqlalchemy import select

from app.learning import mastery, planner
from app.learning.mastery import concepts_of
from app.models import StudyTask, Subject, SubjectExam
from test_quiz import ready_lecture
from conftest import make_user
from test_library import login

T = date(2026, 11, 26)


def setup(db, phone, days=10):
    u = make_user(db, phone=phone); lec = ready_lecture(db, u)
    db.add(SubjectExam(user_id=u.id, subject_id=lec.subject_id, exam_date=T + timedelta(days=days))); db.commit()
    return u, lec


def tasks(db, u): return db.scalars(select(StudyTask).where(StudyTask.user_id == u.id).order_by(StudyTask.due_date, StudyTask.id)).all()


def test_plan_has_lecture_task_and_final_review_before_exam_and_nothing_after(db):
    u, lec = setup(db, "01271000001")
    planner.generate(db, u.id, T); db.commit()
    ts = tasks(db, u)
    assert [t.kind for t in ts] == ["auto", "final"]
    assert ts[0].due_date == T and ts[1].due_date == T + timedelta(days=9)        # day before the exam
    assert all(t.due_date < T + timedelta(days=10) for t in ts)
    assert ts[0].priority == 3 and ts[0].minutes > 30                             # everything unseen counts as weak


def test_weak_concepts_add_an_extra_task_and_regenerate_is_idempotent_and_keeps_manual_and_done(db):
    u, lec = setup(db, "01271000002")
    cs = concepts_of(lec)
    mastery.record(db, u.id, lec, cs[0], False); db.commit()
    planner.generate(db, u.id, T); db.commit()
    assert "weak" in [t.kind for t in tasks(db, u)]
    db.add(StudyTask(user_id=u.id, title="يدوي", due_date=T, kind="manual")); db.commit()
    n = len(tasks(db, u)); planner.generate(db, u.id, T); db.commit()
    assert len(tasks(db, u)) == n                                                  # no duplicates
    auto = next(t for t in tasks(db, u) if t.kind == "auto"); auto.done_at = T and __import__("datetime").datetime.now(__import__("datetime").timezone.utc); db.commit()
    planner.generate(db, u.id, T); db.commit()
    ts = tasks(db, u)
    assert sum(1 for t in ts if t.kind == "auto") == 1 and next(t for t in ts if t.kind == "auto").done_at is not None   # done lecture not re-added
    assert any(t.title == "يدوي" for t in ts)


def test_exam_tomorrow_and_past_or_missing_exam(db):
    u, lec = setup(db, "01271000003", days=1)
    planner.generate(db, u.id, T); db.commit()
    assert all(t.due_date == T for t in tasks(db, u))                              # only today is left
    u2 = make_user(db, phone="01271000004"); ready_lecture(db, u2)
    assert planner.generate(db, u2.id, T) == {"created": 0}                        # no exam date, no plan


def test_api_exam_tasks_overdue_privacy(db):
    u, lec = setup(db, "01271000005", days=30); make_user(db, phone="01271000006")
    c, h = login("01271000005"); o, oh = login("01271000006")
    sid = lec.subject_id
    assert o.put(f"/api/plan/exams/{sid}", json={"exam_date": "2099-01-01"}, headers=oh).status_code == 404
    assert c.put(f"/api/plan/exams/{sid}", json={"exam_date": "2020-01-01"}, headers=h).status_code == 422
    assert c.put(f"/api/plan/exams/{sid}", json={"exam_date": "2099-01-01"}, headers=h).status_code == 200
    assert c.post("/api/plan/generate", headers=h).json()["created"] >= 2
    t = c.post("/api/plan/tasks", json={"title": "قديمة", "due_date": "2020-01-01"}, headers=h).json()
    assert t["overdue"] is True
    lst = c.get("/api/plan/tasks", headers=h).json()
    assert lst["overdue"] == 1 and lst["total"] >= 3
    assert o.get("/api/plan/tasks", headers=oh).json()["total"] == 0
    assert o.patch(f"/api/plan/tasks/{t['id']}", json={"done": True}, headers=oh).status_code == 404
    assert o.delete(f"/api/plan/tasks/{t['id']}", headers=oh).status_code == 404
    d = c.patch(f"/api/plan/tasks/{t['id']}", json={"done": True}, headers=h).json()
    assert d["done"] and not d["overdue"]
    assert c.post("/api/plan/tasks", json={"title": "x", "due_date": "2026-12-01", "priority": 9}, headers=h).status_code == 422
    assert c.post("/api/plan/tasks", json={"title": "x", "due_date": "2026-12-01", "subject_id": 999999}, headers=h).status_code == 404
    assert c.delete(f"/api/plan/tasks/{t['id']}", headers=h).status_code == 204


def test_reminders_count_open_tasks_overdue_and_due_cards_for_the_owner_only(db):
    from datetime import date, timedelta
    from fastapi.testclient import TestClient
    from app.main import app
    from app.models import Flashcard, StudyTask
    from conftest import make_user
    u = make_user(db, phone="01270009001"); o = make_user(db, phone="01270009002")
    today = date.today()
    db.add_all([StudyTask(user_id=u.id, title="مراجعة الكلى", due_date=today, priority=2, minutes=20, kind="manual"),
                StudyTask(user_id=u.id, title="متأخرة", due_date=today - timedelta(days=2), priority=1, minutes=20, kind="manual"),
                StudyTask(user_id=u.id, title="بعدين", due_date=today + timedelta(days=3), priority=1, minutes=20, kind="manual"),
                StudyTask(user_id=o.id, title="لحد تاني", due_date=today, priority=1, minutes=20, kind="manual"),
                Flashcard(user_id=u.id, front="سؤال البطاقة هنا", back="إجابة")])
    db.commit()
    c = TestClient(app)
    me = c.post("/api/auth/login", json={"phone": "01270009001", "password": "password123"}).json()
    r = c.get("/api/plan/reminders").json()
    assert r["today"] == 1 and r["overdue"] == 1 and r["cards_due"] == 1 and "لحد تاني" not in r["titles"] and "بعدين" not in r["titles"]
    assert TestClient(app).get("/api/plan/reminders").status_code == 401
