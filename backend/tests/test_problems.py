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


def test_the_money_caps_are_on_by_default_and_can_be_opened(db):
    """The platform does not spend without a ceiling (the caps went on by default with the router hardening):
    $2 a day in total and $0.10 per student. The trial question cap is a separate decision and stays open."""
    from app.orchestration import budget
    from app.core.settings_store import get_setting, set_setting
    u = make_user(db, phone="01277770047")
    assert float(get_setting(db, "daily_global_budget_usd")) == 2.0
    assert float(get_setting(db, "user_daily_budget_usd")) == 0.10
    assert get_setting(db, "trial_chat_questions") == "0", "the trial question cap is not a money cap"
    # a call estimated above the student's whole daily allowance is refused before it is made
    r = budget.reserve(db, u, "question", 1, 0.5, "cap-1")
    assert not r.ok and r.reason == "daily_user"
    # 0 is not "open": it is the narrowest setting, so a paid call is still refused
    set_setting(db, "user_daily_budget_usd", "0"); db.commit()
    r_zero = budget.reserve(db, u, "question", 1, 0.5, "cap-zero")
    assert not r_zero.ok and r_zero.reason == "daily_user", "0 means no paid spending, never no cap"
    # raising the cap lets the same call through
    set_setting(db, "user_daily_budget_usd", "5"); db.commit()
    r2 = budget.reserve(db, u, "question", 1, 0.5, "cap-2")
    assert r2.ok
    set_setting(db, "user_daily_budget_usd", "0.10"); db.commit()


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


def test_web_push_subscribe_send_and_cleanup(db, monkeypatch):
    from app.core import push
    from app.models import PushSub
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    monkeypatch.setattr(push, "synchronous", True)
    sent = []
    def fake(sub, payload, priv, contact):
        sent.append((sub["endpoint"], payload))
        if "gone" in sub["endpoint"]:
            class R: status_code = 410
            e = Exception("gone"); e.response = R(); raise e
    monkeypatch.setattr(push, "sender", fake)
    u = make_user(db, phone="01277770048"); c, h = login("01277770048")
    k = c.get("/api/push/key").json()["public_key"]
    assert k and len(k) > 80 and c.get("/api/push/key").json()["public_key"] == k          # stable key pair
    keys = {"p256dh": "B" * 87, "auth": "a" * 22}
    bad = c.post("/api/push/subscribe", json={"endpoint": "https://evil.example/x", "keys": keys}, headers=h)
    assert bad.status_code == 422 and bad.json()["detail"] == "bad_push_endpoint"        # no arbitrary hosts (SSRF)
    assert c.post("/api/push/subscribe", json={"endpoint": "http://fcm.googleapis.com/x", "keys": keys}, headers=h).status_code == 422
    ok = "https://fcm.googleapis.com/fcm/send/abc"
    assert c.post("/api/push/subscribe", json={"endpoint": ok, "keys": keys}, headers=h).status_code == 200
    assert c.post("/api/push/subscribe", json={"endpoint": "https://updates.push.services.mozilla.com/gone1", "keys": keys}, headers=h).status_code == 200
    from app.core.errorlog import notify
    notify(db, u.id, "اتحلت المشكلة اللي واجهتك."); db.commit()
    assert {e for e, _ in sent} == {ok, "https://updates.push.services.mozilla.com/gone1"}
    assert "اتحلت" in sent[0][1] and "lecture" not in sent[0][1]
    db.expire_all()
    left = [s.endpoint for s in db.scalars(select(PushSub).where(PushSub.user_id == u.id))]
    assert left == [ok]                                                                   # the 410 device was forgotten
    c.post("/api/push/unsubscribe", json={"endpoint": ok}, headers=h)
    db.expire_all(); assert not db.scalars(select(PushSub).where(PushSub.user_id == u.id)).all()


def test_real_vapid_encryption_path_runs_without_network(db, monkeypatch):
    """The real pywebpush call is used up to the HTTP post, which is replaced: proves the key format and payload encryption work."""
    from app.core import push
    import pywebpush
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    got = {}
    class Resp:
        status_code = 201; ok = True; text = ""; headers = {}
    def fake_post(url, data=None, headers=None, timeout=None, **k):
        got["url"], got["headers"], got["len"] = url, headers, len(data or b""); return Resp()
    monkeypatch.setattr(pywebpush.requests, "post", fake_post)
    u = make_user(db, phone="01277770049")
    pub = push.ensure_keys(db); db.commit()
    from app.core.push import get_setting
    priv = secrets_dec(get_setting(db, "vapid_private_enc"))
    dev = ec.generate_private_key(ec.SECP256R1())
    dev_pub = dev.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    import base64
    b64 = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()
    push._real_sender({"endpoint": "https://fcm.googleapis.com/fcm/send/zzz", "keys": {"p256dh": b64(dev_pub), "auth": b64(b"0123456789abcdef")}}, '{"title":"t"}', priv, "mailto:a@b.co")
    assert got["url"].startswith("https://fcm.googleapis.com") and got["len"] > 20 and "vapid" in got["headers"]["Authorization"].lower()


def secrets_dec(x):
    from app.core import secrets
    return secrets.decrypt(x)
