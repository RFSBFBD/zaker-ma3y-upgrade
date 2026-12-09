"""A free key costs no money.

Cloudflare Workers AI (and a model on our own machine) sits in tier 1: the free allocation, no dollars. The router used
to charge every call at the provider's paid rate, so free usage filled the student's daily money budget and the gate
closed with "you reached your daily limit" on work that cost nothing. The tokens and the request count are still
recorded, so the admin keeps a real question counter; only the money column stays at zero.
"""
from sqlalchemy import select

from app.models import AiCallLog, LedgerEntry
from app.orchestration import router as router_mod
from app.orchestration.agent import run_goal
from app.orchestration.provider import GenResult
from conftest import make_user
from test_agent import mk_lecture

ANSWER = '{"answer": "الزورب بيتحسب من عدد اللمعان في الثانية.", "cites": [1], "supported": true}'


class Fake:
    """Answers the real pipeline's prompt with a valid answer object, and prices itself like a paid model."""
    name = "fake"
    model = "m-1"

    def __init__(self):
        self.calls = 0

    def estimate_cost(self, tokens_in, tokens_out, audio=False):
        return (tokens_in * 0.35 + tokens_out * 0.75) / 1e6     # a paid rate: the point is that a free key must not use it

    def generate(self, system, prompt, json_mode=False, timeout=None):
        self.calls += 1
        return GenResult(ANSWER, 1200, 200)


def _run(db, tier, phone, key):
    u = make_user(db, phone=phone)
    lec = mk_lecture(db, u, "الزورب بيتحسب من عدد اللمعان في الثانية. الجهاز الأزرق بيسجل اللمعان كل دقيقة.")
    lec.status = "ready"; db.commit()
    fake = Fake()
    r = router_mod.Router("qa", [router_mod.Candidate(provider=fake, label=f"fake-tier{tier}", tier=tier)])
    run = run_goal(db, r, u, "answer", key, lec.id, {"question": "إزاي الزورب بيتحسب؟", "intent": "ask", "lang": None})
    return run, fake


def test_tier_one_is_the_free_tier():
    assert router_mod.Candidate(provider=Fake(), label="cf", tier=1).free is True
    assert router_mod.Candidate(provider=Fake(), label="gemini", tier=2).free is False


def test_a_free_answer_costs_zero_money_and_still_counts_its_tokens(db):
    run, fake = _run(db, 1, "01280000081", "free-cost-1")
    assert run.status == "done", run.error
    assert fake.calls >= 1
    assert run.cost_usd == 0.0, "a free key must not spend the student's money budget"

    led = db.execute(select(LedgerEntry).where(LedgerEntry.idem_key.like("run%d:%%" % run.id))).scalars().all()
    assert led and all(e.cost_usd == 0.0 for e in led), "the ledger, which the caps read, stays at zero"

    log = db.execute(select(AiCallLog).where(AiCallLog.provider == "fake-tier1").order_by(AiCallLog.id.desc())).scalars().first()
    assert log is not None and log.ok
    assert log.tokens_in > 0 and log.tokens_out > 0, "the question counter and the token count are still recorded"
    assert log.cost_usd == 0.0


def test_a_paid_key_still_records_what_it_cost(db):
    run, _ = _run(db, 2, "01280000082", "paid-cost-1")
    assert run.status == "done", run.error
    assert run.cost_usd > 0.0
    log = db.execute(select(AiCallLog).where(AiCallLog.provider == "fake-tier2").order_by(AiCallLog.id.desc())).scalars().first()
    assert log is not None and log.cost_usd > 0.0


def test_a_zero_cap_means_no_paid_spending_not_no_cap(db):
    """0 used to read as "no cap", which is the widest reading of the safest-looking number. It is now the narrowest:
    no paid call passes, and a call that costs nothing still does."""
    from app.core.settings_store import set_setting
    set_setting(db, "daily_global_budget_usd", "0")
    set_setting(db, "user_daily_budget_usd", "0")
    db.commit()
    free_run, free_fake = _run(db, 1, "01280000083", "zero-cap-free")
    assert free_run.status == "done", free_run.error          # free tier: nothing is spent, so a 0 cap cannot block it
    assert free_fake.calls >= 1 and free_run.cost_usd == 0.0
    paid_run, _ = _run(db, 2, "01280000084", "zero-cap-paid")
    assert paid_run.status != "done", "a paid key must not answer while the money cap is 0"
    assert paid_run.cost_usd == 0.0
