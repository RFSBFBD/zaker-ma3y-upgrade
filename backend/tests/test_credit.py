"""HTTP 402 from a provider is a wallet, not a fault: it stops at once, is not retried, does not switch model, and it is
reported as its own reason so the admin can say "out of credit" instead of showing a generic provider error.

A real OpenRouter balance reached zero on 2026-12-09: every call returned 402, the app burned a retry plus a model switch,
and the run said provider_error, which read like a network problem.
"""
import httpx

from app.orchestration.provider import InsufficientCredit, OpenRouterProvider
from app.orchestration.agent import run_goal
from conftest import make_user
from test_agent import mk_lecture


def test_a_402_stops_at_once_and_never_tries_the_next_model():
    seen = []

    def handler(req):
        seen.append(req)
        return httpx.Response(402, json={"error": {"message": "Insufficient credits"}})

    p = OpenRouterProvider("KEY-7", ["m-1", "m-2"], httpx.Client(transport=httpx.MockTransport(handler)))
    try:
        p.generate("s", "p")
        raise AssertionError("expected InsufficientCredit")
    except InsufficientCredit as e:
        assert "http_402" in str(e)
    assert len(seen) == 1, "a 402 is the account, not the model: no second model may be tried"


def test_a_402_run_fails_with_insufficient_credit_and_is_not_retried(db):
    class OutOfCredit:
        name, model = "openrouter", "m-1"
        calls = 0

        def estimate_cost(self, tokens_in, tokens_out, audio=False):
            return (tokens_in + tokens_out) / 1e6

        def generate(self, system, prompt, json_mode=False):
            OutOfCredit.calls += 1
            raise InsufficientCredit("http_402")

    u = make_user(db, phone="01280000061")
    lec = mk_lecture(db, u, "الزورب بيتحسب من عدد اللمعان في الثانية."); lec.status = "ready"; db.commit()
    run = run_goal(db, OutOfCredit(), u, "answer", "credit-1", lec.id, {"question": "إزاي الزورب بيتحسب؟", "intent": "ask", "lang": None})
    assert run.status == "failed" and run.error == "insufficient_credit"
    assert OutOfCredit.calls == 1, "no retry: a wallet does not refill between two tries"
