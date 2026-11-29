"""Friendly errors, automatic retry, admin problem log with a resolve button, and the notification to the student."""
from __future__ import annotations
from sqlalchemy import select

from app.core.errorlog import FRIENDLY, log_error
from app.jobs import worker
from app.lectures import service
from app.models import ErrorLog, Lecture, Notification, Upload
from app.orchestration.provider import GenResult, ProviderError
from conftest import FakeProvider, GOOD_PACK, make_user
from test_library import login
from test_lifecycle import subj
from test_image_ingest import png, Ocr, drain, T1


class Flaky(Ocr):
    def __init__(self, fails):
        super().__init__([T1])
        self.fails = fails

    def ocr_image(self, data, mime):
        if self.fails > 0:
            self.fails -= 1
            raise ProviderError("boom")
        return super().ocr_image(data, mime)


def _run_all(db, p):
    from datetime import datetime, timedelta, timezone
    from app.models import Job
    for _ in range(8):
        for j in db.scalars(select(Job).where(Job.status == "queued")):
            j.run_after = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
        if not worker.run_once(db, p):
            break
        while worker.run_once(db, p):
            pass
    db.expire_all()


def test_transient_ai_failure_is_retried_by_itself_and_nothing_is_logged(db):
    u = make_user(db, phone="01277770041"); s = subj(db, u)
    lec, _ = service.ingest_images(db, u, s.id, "صور", [png(201)])
    db.commit()
    _run_all(db, Flaky(2))
    lec = db.get(Lecture, lec.id)
    assert lec.transcript and lec.status in ("ready", "processing")
    assert not list(db.scalars(select(ErrorLog)))


def test_persistent_failure_ends_friendly_is_logged_with_account_and_reason(db):
    u = make_user(db, phone="01277770042"); s = subj(db, u)
    lec, _ = service.ingest_images(db, u, s.id, "صور", [png(202)])
    db.commit()
    _run_all(db, Flaky(99))
    lec = db.get(Lecture, lec.id)
    assert lec.status == "failed" and lec.error == "provider_error"
    from app.api.student import ERROR_AR
    assert ERROR_AR["provider_error"] == FRIENDLY and "الذكاء" not in FRIENDLY and "خطأ" not in FRIENDLY
    e = db.scalar(select(ErrorLog).where(ErrorLog.user_id == u.id))
    assert e and e.status == "open" and e.code == "provider_error" and e.lecture_id == lec.id


def test_admin_sees_error_with_account_name_resolves_and_student_is_notified(db):
    st = make_user(db, phone="01277770043", name="سارة الطالبة"); ad = make_user(db, phone="01277770044", role="admin")
    log_error(db, st.id, "convert", "provider_error", "http_503", None)
    log_error(db, st.id, "convert", "provider_error", "http_503", None)
    db.commit()
    c, h = login("01277770044")
    rows = c.get("/api/admin/errors", headers=h).json()
    mine = [r for r in rows if r["account"] == "سارة الطالبة"]
    assert len(mine) == 1 and mine[0]["count"] == 2 and mine[0]["detail"] == "http_503"
    assert c.post(f"/api/admin/errors/{mine[0]['id']}/resolve", headers=h).status_code == 200
    s, hs = login("01277770043")
    n = s.get("/api/notifications", headers=hs).json()
    assert len(n) == 1 and "اتحلت" in n[0]["text"]
    assert s.post("/api/notifications/read", headers=hs).status_code == 204
    assert s.get("/api/notifications", headers=hs).json() == []
    assert c.post(f"/api/admin/errors/{mine[0]['id']}/resolve", headers=h).json().get("already")
    assert s.get("/api/admin/errors", headers=hs).status_code == 403        # a student cannot read the log


def test_client_reports_its_own_failure_after_retries(db):
    st = make_user(db, phone="01277770045", name="طالب شبكة")
    db.commit()
    c, h = login("01277770045")
    r = c.post("/api/client-errors", headers=h, json={"source": "upload", "code": "network", "detail": "failed to fetch after 3 tries"})
    assert r.status_code == 204
    e = db.scalar(select(ErrorLog).where(ErrorLog.user_id == st.id))
    assert e and e.code == "network" and e.source == "upload"


def test_unexpected_crash_returns_friendly_json_and_is_logged(db, monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    u = make_user(db, phone="01277770046"); sb = subj(db, u)
    service.ingest_images(db, u, sb.id, "x", [png(210)]); db.commit()
    c, h = login("01277770046")
    import app.api.student as st
    monkeypatch.setattr(st, "lecture_card", lambda *a, **k: 1 / 0)
    cc = TestClient(app, raise_server_exceptions=False)
    cc.cookies = c.cookies
    r = cc.get("/api/lectures")
    assert r.status_code == 500
    d = r.json()["detail"]
    assert d["code"] == "server_error" and "ZeroDivision" not in d["message"] and "الخدمة مشغولة" in d["message"]
    db.expire_all()
    e = db.scalar(select(ErrorLog).where(ErrorLog.user_id == u.id, ErrorLog.source == "server"))
    assert e and "ZeroDivisionError" in e.detail and "/api/lectures" in e.detail


def test_usage_caps_are_open_by_default_and_can_be_switched_back_on(db):
    from app.orchestration import budget
    from app.core.settings_store import get_setting, set_setting
    u = make_user(db, phone="01277770047")
    for k in ("daily_global_budget_usd", "user_daily_budget_usd", "trial_chat_questions"):
        assert get_setting(db, k) == "0"
    r = budget.reserve(db, u, "question", 1, 50.0, "open-1")
    assert r.ok
    set_setting(db, "user_daily_budget_usd", "0.5")
    r2 = budget.reserve(db, u, "question", 1, 50.0, "open-2")
    assert not r2.ok and r2.reason == "daily_user"
    set_setting(db, "user_daily_budget_usd", "0"); db.commit()


def test_broad_questions_are_detected_and_get_wider_retrieval():
    from app.orchestration.study import is_broad, retrieve, segment_transcript, BROAD_K
    for q in ["اذكر كل أنواع الخلايا في المحاضرة", "اذكر الوحدات من الخامسة للثامنة", "عدد مراحل الانقسام", "كل الأعراض اللي اتذكرت",
              "List all the stages of mitosis", "name every enzyme mentioned"]:
        assert is_broad(q), q
    for q in ["إيه وظيفة وحدة الكراتو؟", "كام ألف خلية في وحدة الدرومال؟", "what is the function of the kidney", "إيه الفرق بين الشريان والوريد؟"]:
        assert not is_broad(q), q
    text = "\n\n".join(f"الفقرة {i}: الخلية رقم {i} تحتوي على مادة الكلية الخاصة بالنوع {i} وتعمل بشكل مستقل جدا في الجسم." * 3 for i in range(1, 40))
    segs = segment_transcript(text)
    assert len(retrieve(segs, "الخلية مادة", 5)) == 5 and len(retrieve(segs, "الخلية مادة", BROAD_K)) == min(BROAD_K, len(segs))
