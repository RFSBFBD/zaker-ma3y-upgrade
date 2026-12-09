"""Distribution: no primary and no fallback, traffic split in proportion to weight x quality.

The owner's rule (2026-12-09): "مفيش أساسي ومش أساسي، عايز نظام يوزع التوكن على الموديلات كلها" - but a model that
leaks an answer, invents a number or answers in the wrong language gets quality 0 and is never routed to at all, and a
paid model with no money ceiling of its own is never routed to either.
"""
from app.orchestration import router


class Fake:
    name = "fake"
    model = "m"
    def estimate_cost(self, tokens_in, tokens_out, audio=False): return 0.0
    def generate(self, system, prompt, json_mode=False, timeout=None): raise AssertionError("not called here")


def _c(label, tier=1, weight=100, quality=1.0, daily_usd=0.0, spent=0.0, priority=100):
    return router.Candidate(provider=Fake(), label=label, tier=tier, weight=weight, quality=quality,
                            daily_usd=daily_usd, spent_usd=spent, priority=priority, row_id=1)


def _leaders(cands, n, board=None):
    router.reset_wrr()
    out = []
    for _ in range(n):
        out.append(router.order(list(cands), "standard", board=board, distribute=True)[0].label)
    return out


class Board:
    """A health board with fixed scores: board.score() folds the weight in, like the real one."""
    def __init__(self, scores):
        self.scores = scores
    def score(self, label, weight=100, remaining=1.0, tier_fit=False, prior=None):
        return self.scores.get(label, 1.0) * (weight / 100.0)
    def snapshot(self, label):
        return {}


def test_smooth_wrr_splits_in_proportion_to_weight_times_quality():
    cands = [_c("a", weight=50), _c("b", weight=30), _c("c", weight=20)]
    got = _leaders(cands, 10)
    assert got.count("a") == 5 and got.count("b") == 3 and got.count("c") == 2, got


def test_quality_halves_a_keys_share():
    cands = [_c("a", weight=100, quality=1.0), _c("b", weight=100, quality=0.5)]
    got = _leaders(cands, 12)
    assert got.count("a") == 8 and got.count("b") == 4, got


def test_a_zero_quality_key_never_gets_a_request():
    cands = [_c("good", weight=10), _c("leaks", weight=1000, quality=0.0)]
    got = _leaders(cands, 20)
    assert set(got) == {"good"}, got


def test_a_paid_key_with_no_money_ceiling_is_never_routed_to():
    cands = [_c("free", weight=1), _c("paid", tier=2, weight=1000, daily_usd=0.0)]
    got = _leaders(cands, 20)
    assert set(got) == {"free"}, got


def test_a_key_that_spent_its_daily_ceiling_is_skipped():
    cands = [_c("free", weight=1), _c("paid", tier=2, weight=1000, daily_usd=1.0, spent=1.0)]
    got = _leaders(cands, 20)
    assert set(got) == {"free"}, got


def test_a_paid_key_under_its_ceiling_joins_the_distribution():
    cands = [_c("free", weight=1), _c("paid", tier=2, weight=1, daily_usd=1.0, spent=0.2)]
    got = _leaders(cands, 10)
    assert got.count("paid") > 0 and got.count("free") > 0, got


def test_distribution_off_keeps_the_admin_chain():
    cands = [_c("primary", weight=1), _c("second", weight=1000)]
    assert router.order(list(cands), "standard")[0].label == "primary"


def test_the_monthly_money_ceiling_ships_closed(db):
    from app.core.settings_store import get_setting, set_setting
    from app.orchestration import budget
    from conftest import make_user
    from app.core.config import DEFAULT_SETTINGS
    assert DEFAULT_SETTINGS["monthly_global_budget_usd"] == "0", "the shipped default is closed, not a number"
    u = make_user(db, phone="01290000001")
    set_setting(db, "monthly_global_budget_usd", "0"); db.commit()
    r = budget.reserve(db, u, "question", 1, 0.01, "monthly-closed")
    assert not r.ok and r.reason == "monthly_global", r
    free = budget.reserve(db, u, "question", 1, 0.0, "monthly-free")
    assert free.ok


def test_a_key_that_keeps_failing_loses_share_without_anyone_editing_a_number():
    """The measured quality is a prior; the live health score is what makes the weight move on its own."""
    got = _leaders([_c("good", weight=100), _c("bad", weight=100)], 10, board=Board({"good": 1.0, "bad": 0.25}))
    assert got.count("good") == 8 and got.count("bad") == 2, got


def test_a_wrong_language_answer_is_charged_to_the_key_that_served_it():
    """gemma answered an Arabic question half in English (0.48 Arabic). The five-case measurement caught it once; this
    hook catches it on production traffic, which is where the next model will break."""
    from app.orchestration import agent, health
    health.BOARD.reset()
    class Served:
        label = "gemma"
    class P:
        name = "router"
        served = Served()
    q = "إيه هدف الـ INR في المرضى اللي عندهم صمامات ميكانيكية؟"
    a = "The target INR for patients with mechanical valves is 2.5 to 3.5, and the dose must be adjusted."
    assert agent.note_wrong_language(P(), q, a) == "gemma"
    snap = health.BOARD.snapshot("gemma")
    assert snap["fail"] >= 1 and snap["last_error"] == "wrong_language", snap
    assert agent.note_wrong_language(P(), "What is the target INR?", "The target INR is 2.5 to 3.5.") == ""
