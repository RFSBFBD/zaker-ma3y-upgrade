"""The owner's decision (2026-12-09): «الموديل خليه يعمل كل حاجة» — the free tier serves every request by default.

What makes that safe is the provider we choose (its written terms say it does not train on the data), not a code guard.
The switch (``ai_free_scope``) is still there so the admin can tighten the rule without a deploy, and the per-provider
mark (``trains_on_data``) records what each provider's terms say.
"""
from sqlalchemy import delete

from app.core.settings_store import set_setting
from app.models import AiProviderRow, AiRoute
from app.orchestration import health, lanes, registry, router as router_mod, tiers
from test_ai_router import _setup

CF = ("cf", "cloudflare", {"account_id": "acct1234"})
PAID = ("paid", "openai_compat", {"base_url": "https://paid.example", "model": "m"})


def _scope(db, value: str) -> None:
    set_setting(db, "ai_free_scope", value)
    set_setting(db, "ai_preset_auto", "0")     # the routes are not what these tests are about
    db.commit()


def test_the_lanes_say_which_tasks_carry_real_student_content():
    assert lanes.carries_user_content("qa") is True
    assert lanes.carries_user_content("summary") is True
    assert lanes.carries_user_content("video") is True
    assert lanes.carries_user_content("admin") is False


def test_the_derived_answer_follows_each_providers_written_terms():
    cf = AiProviderRow(name="cf", kind="cloudflare", base_url="", account_id="a")
    local = AiProviderRow(name="local", kind="self_hosted", base_url="http://127.0.0.1:8000/v1")
    paid = AiProviderRow(name="paid", kind="openai_compat", base_url="https://paid.example", daily_usd=1.0)
    gateway = AiProviderRow(name="or", kind="openrouter", base_url="", daily_usd=1.0)
    assert tiers.trains_on_data(cf) is False      # "Cloudflare does not use Customer Content ... to train AI models"
    assert tiers.trains_on_data(local) is False   # never leaves the box
    assert tiers.trains_on_data(paid) is False    # paid quota: Google does not use it to improve products
    assert tiers.trains_on_data(gateway) is True  # the upstream provider decides, and some of them may train


def test_the_admins_mark_beats_the_derived_answer():
    cf = AiProviderRow(name="cf", kind="cloudflare", base_url="", account_id="a")
    cf.trains_on_data = False
    paid = AiProviderRow(name="paid", kind="openai_compat", base_url="https://paid.example", daily_usd=1.0)
    paid.trains_on_data = True
    assert tiers.trains_on_data(cf) is False
    assert tiers.trains_on_data(paid) is True


def test_by_default_the_free_key_serves_a_student_question(db, monkeypatch):
    """The default is "all": the free tier is the primary path, student content included."""
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771141", [CF, PAID])
    set_setting(db, "ai_preset_auto", "0")     # the automatic split would pin qa to the paid key; this test is the default
    db.execute(delete(AiRoute))                # and the routes it already wrote have to go too
    db.commit()
    health.BOARD.reset()
    p = registry.resolve(db, "qa", user_id=uid)
    assert isinstance(p, router_mod.Router)
    assert p.candidates[0].label == "cf"                    # the free key leads, not the paid one


def test_a_stricter_scope_keeps_student_content_off_the_free_key(db, monkeypatch):
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771148", [CF, PAID])
    _scope(db, "general_only")
    health.BOARD.reset()
    p = registry.resolve(db, "qa", user_id=uid)
    assert isinstance(p, router_mod.Router)
    assert "cf" not in [c.label for c in p.candidates]


def test_admin_work_still_uses_the_free_key(db, monkeypatch):
    """The free path has to exist and work: the platform's own work carries no student content."""
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771142", [CF, PAID])
    _scope(db, "general_only")
    health.BOARD.reset()
    p = registry.resolve(db, "admin", user_id=uid)
    assert isinstance(p, router_mod.Router)
    assert "cf" in [c.label for c in p.candidates]


def test_a_training_gateway_never_gets_student_content_even_with_scope_all(db, monkeypatch):
    """OpenRouter is a gateway: its upstream providers decide, and some of them may train. So it is treated as training
    until the admin marks it, and that holds whatever the scope says."""
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771149", [("or", "openrouter", {}), PAID])
    _scope(db, "all")
    health.BOARD.reset()
    p = registry.resolve(db, "qa", user_id=uid)
    assert "or" not in [c.label for c in p.candidates]      # student content: the gateway is filtered out
    assert registry.resolve(db, "admin", user_id=uid) is not None   # admin work still gets served (by the paid key here,
                                                                    # because a gateway row without a key cannot be built)


def test_scope_all_lets_the_free_key_serve_a_student_question(db, monkeypatch):
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771143", [CF, PAID])
    _scope(db, "all")
    health.BOARD.reset()
    p = registry.resolve(db, "qa", user_id=uid)
    assert "cf" in [c.label for c in p.candidates]


def test_scope_off_keeps_even_admin_work_off_the_free_key(db, monkeypatch):
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771144", [CF, PAID])
    _scope(db, "off")
    health.BOARD.reset()
    p = registry.resolve(db, "admin", user_id=uid)
    assert "cf" not in [c.label for c in p.candidates]


def test_a_stricter_scope_with_only_a_free_key_refuses_instead_of_leaking(db, monkeypatch):
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771145", [CF])
    _scope(db, "general_only")
    health.BOARD.reset()
    assert registry.resolve(db, "qa", user_id=uid) is None      # refused, not sent to a training tier


def test_the_scope_is_a_setting_the_admin_can_change_without_a_deploy(db, monkeypatch):
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771146", [CF, PAID])
    _scope(db, "general_only")
    assert ac.get("/api/admin/ai/router", headers=ah).json()["settings"]["free_scope"] == "general_only"
    assert ac.put("/api/admin/ai/router/settings", json={"free_scope": "all"}, headers=ah).json()["free_scope"] == "all"
    assert ac.put("/api/admin/ai/router/settings", json={"free_scope": "sometimes"}, headers=ah).status_code == 422


def test_the_preset_follows_the_scope(db, monkeypatch):
    ac, ah, ids, uid = _setup(db, monkeypatch, "01277771147", [CF, PAID])
    rows = list(db.query(AiProviderRow).all())
    rec_all = tiers.recommended(rows, tiers.SCOPE_ALL)          # the default: the free tier does everything
    assert rec_all["summary"] == ids["cf"] and rec_all["qa"] == ids["cf"]
    rec_strict = tiers.recommended(rows, tiers.SCOPE_GENERAL)   # a tightened rule: bulk work moves to paid
    assert rec_strict["summary"] == ids["paid"]
