"""A spent free allowance is not a rate limit and not a fault.

Cloudflare Workers AI gives 10,000 neurons a day (reset 00:00 UTC) and then fails every call. A 429 whose own body says
the allowance is spent has to reach the student as its own Arabic message instead of the generic "busy, try later" line,
must not be retried (no retry now can help), and has to be visible to the admin.

Honest limit: the exact live body for a spent neuron allowance has not been observed, so the classifier matches the
phrasings Cloudflare's documentation and error pages use. A 429 without those words stays a plain rate limit, which is
the safe side: telling a student "the allowance is gone for today" when a retry in 60 seconds would work is worse than
the generic line.
"""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import HTTPException

from app.api import student
from app.core.errorlog import SYSTEM_CODES
from app.models import AiProviderRow, ErrorLog
from app.orchestration import router as router_mod
from app.orchestration.agent import run_goal
from app.orchestration.provider import CloudflareProvider, QuotaExhausted, RateLimited
from conftest import make_user
from test_agent import mk_lecture

NEURON_BODY = {"errors": [{"code": 4006, "message": "daily free allocation of 10,000 neurons exceeded"}],
               "success": False}


def _cf(status: int, body: dict, headers: dict | None = None) -> CloudflareProvider:
    def handler(req):
        return httpx.Response(status, json=body, headers=headers or {})
    return CloudflareProvider("TOKEN", "acct123", client=httpx.Client(transport=httpx.MockTransport(handler)))


class QuotaFake:
    """A provider whose account has spent its daily allowance."""
    name, model = "cloudflare", "@cf/openai/gpt-oss-120b"
    calls = 0

    def estimate_cost(self, tokens_in, tokens_out, audio=False):
        return 0.0

    def generate(self, system, prompt, json_mode=False, timeout=None):
        QuotaFake.calls += 1
        raise QuotaExhausted("quota_exhausted")


def test_a_429_that_says_the_allowance_is_spent_is_a_quota():
    with pytest.raises(QuotaExhausted) as e:
        _cf(429, NEURON_BODY).generate("s", "p")
    assert "quota_exhausted" in str(e.value)


def test_a_429_that_only_asks_to_wait_is_still_a_rate_limit():
    p = _cf(429, {"error": {"message": "rate limit exceeded, slow down"}}, {"retry-after": "30"})
    with pytest.raises(RateLimited) as e:
        p.generate("s", "p")
    assert e.value.retry_after == 30.0, "a per-minute limit keeps the provider's own wait"


def test_a_quota_run_gets_its_own_reason_and_is_not_retried(db):
    QuotaFake.calls = 0
    u = make_user(db, phone="01280000071")
    lec = mk_lecture(db, u, "الزورب بيتحسب من عدد اللمعان في الثانية."); lec.status = "ready"; db.commit()
    run = run_goal(db, QuotaFake(), u, "answer", "quota-1", lec.id, {"question": "إزاي الزورب بيتحسب؟", "intent": "ask", "lang": None})
    assert run.status == "failed" and run.error == "ai_quota_exhausted"
    assert QuotaFake.calls == 1, "a spent daily allowance does not refill between two tries"


def test_the_student_reads_the_quota_message_and_the_admin_hears_about_it(db):
    assert "ai_quota_exhausted" in SYSTEM_CODES, "the admin's problem log must carry it"

    class Run:
        error, lecture_id = "ai_quota_exhausted", None

    u = make_user(db, phone="01280000072")
    with pytest.raises(HTTPException) as e:
        student._run_failed(db, u, Run())
    assert e.value.status_code == 422, "a spent allowance is not a server fault"
    msg = e.value.detail["message"]
    assert msg == student.ERROR_AR["ai_quota_exhausted"]
    assert msg != student.FRIENDLY, "not the generic busy line"
    assert "الحد المجاني" in msg and "٢ بالليل" in msg

    row = db.query(ErrorLog).filter(ErrorLog.code == "ai_quota_exhausted").first()
    assert row is not None, "the admin gets a problem row, not silence"


def test_the_reset_wait_is_the_next_utc_midnight():
    now = datetime(2026, 12, 9, 10, 0, tzinfo=timezone.utc)
    assert router_mod._until_quota_reset(now) == timedelta(hours=14, minutes=5)


def test_the_key_is_benched_until_the_provider_resets(db):
    row = AiProviderRow(name="cf-quota-test", kind="cloudflare", model="@cf/openai/gpt-oss-120b")
    db.add(row); db.commit()
    cand = router_mod.Candidate(provider=QuotaFake(), label="cf-quota-test", tier=1, row_id=row.id)
    before = datetime.now(timezone.utc)
    router_mod.Router._cool_down_after(cand, QuotaExhausted("quota_exhausted"))
    db.refresh(row)
    assert row.cooldown_until is not None and row.cooldown_until > before + timedelta(hours=1), \
        "a spent daily allowance benches the key for hours, not the 15-minute rate-limit default"
    assert db.query(ErrorLog).filter(ErrorLog.code.like("%quota_spent%")).first() is not None
