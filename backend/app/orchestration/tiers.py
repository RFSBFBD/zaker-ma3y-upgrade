"""Which tier a provider sits in, and the routing preset the admin can apply in one press.

Tier 1 is the cheap tier: Cloudflare Workers AI, or a model running on our own server (an OpenAI-compatible endpoint on a
local address). Tier 2 is a paid API (Gemini, Claude, or a hosted OpenAI-compatible endpoint). Cheap work goes to tier 1 and
accuracy work to tier 2; when a tier has no provider the other one covers everything, so the platform never goes dark just
because only one key exists. Nothing here writes: the caller applies the result to the routes table.
"""
from __future__ import annotations
from urllib.parse import urlparse

# The tasks whose answers the student reads as study material: a wrong answer here is a wrong fact.
ACCURACY_TASKS = ("qa", "explain", "video", "admin")
# The bulk work: many cheap calls per lecture.
CHEAP_TASKS = ("summary", "quiz", "flashcards", "concept_map")

_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"}

# Who may see a free tier. This is an admin setting (ai_free_scope), not a constant, so flipping it needs no code change
# and no deploy. The owner's rule (2026-12-09): a free tier may be used, but real student content never stays on a provider
# that trains on what it is sent.
SCOPE_OFF = "off"             # never use a training provider
SCOPE_GENERAL = "general_only"  # only work that carries no real student content
SCOPE_ALL = "all"             # everywhere (testing only)
SCOPES = (SCOPE_OFF, SCOPE_GENERAL, SCOPE_ALL)


def free_scope(db) -> str:
    """The admin's answer to "who may see a free tier", with a safe default if the setting is missing or wrong."""
    try:
        from ..core.settings_store import get_setting
        v = get_setting(db, "ai_free_scope")
    except Exception:  # noqa: BLE001 - routing must work even when the settings table cannot be read
        return SCOPE_GENERAL
    return v if v in SCOPES else SCOPE_GENERAL


def trains_on_data(row) -> bool:
    """Does this provider train on what we send it?

    The admin's own mark on the provider wins; otherwise it is derived from the provider's own written terms, read on
    2026-12-09:

    - Cloudflare Workers AI: False. "Zero data retention ... Cloudflare does not use Customer Content processed by
      Workers AI to train AI models." https://developers.cloudflare.com/workers-ai/platform/data-usage/
    - Our own machine (self_hosted / a local OpenAI-compatible endpoint): False. The text never leaves the box.
    - OpenRouter: True by default. It is a gateway: the terms that decide are the upstream provider's, and OpenRouter's
      own table marks some of them "may train" (NVIDIA, DeepSeek, Liquid) while others do not
      (https://openrouter.ai/docs/features/privacy-and-logging). Until the admin names the upstream and marks it, a
      gateway is treated as training.
    - A paid API (Gemini paid, Claude, a hosted OpenAI-compatible endpoint): False. Gemini's terms say so for paid quota
      only: "When you use Paid Services ... Google doesn't use your prompts ... to improve our products"
      (https://ai.google.dev/gemini-api/terms), which is exactly why the unpaid quota is not used as a free tier.
    """
    mark = getattr(row, "trains_on_data", None)
    if mark is not None:
        return bool(mark)
    kind = getattr(row, "kind", "")
    if kind == "cloudflare":
        return False
    if kind == "openrouter":
        return True
    if is_local_url(getattr(row, "base_url", "")):
        return False
    return False


def is_local_url(url: str | None) -> bool:
    """A self-hosted model: no public host name, a loopback address, a private range, or a docker-internal name."""
    host = (urlparse(url or "").hostname or "").lower()
    if not host:
        return False
    if host in _LOCAL_HOSTS or host.endswith(".local") or host.endswith(".internal") or host.endswith(".lan"):
        return True
    if "." not in host:                      # a bare container/service name such as "ollama" or "vllm"
        return True
    if host.startswith("10.") or host.startswith("192.168."):
        return True
    if host.startswith("172."):
        try:
            second = int(host.split(".")[1])
        except (IndexError, ValueError):
            return False
        return 16 <= second <= 31
    return False


def tier_of(row) -> int:
    """1 = free/local, 2 = paid API. Cloudflare Workers AI is the free tier by decision; an OpenAI-compatible endpoint is
    tier 1 only when it points at our own machine."""
    kind = getattr(row, "kind", "")
    if kind == "cloudflare":
        return 1
    if kind == "self_hosted":
        return 1
    if kind == "openai_compat":
        return 1 if is_local_url(getattr(row, "base_url", "")) else 2
    return 2


def recommended(rows, scope: str = SCOPE_GENERAL) -> dict[str, int | None]:
    """task -> provider id, in the admin's own priority order. The first provider of each tier wins that tier.

    With the owner's rule in force (anything but "all"), the bulk tasks carry lecture text, so they go to a paid provider
    first; the free one is only named when there is nothing else, and the router's guard then refuses to send it content."""
    ordered = sorted(rows, key=lambda r: (getattr(r, "priority", 100) or 100, r.id))
    free = [r for r in ordered if tier_of(r) == 1]
    paid = [r for r in ordered if tier_of(r) == 2]
    cheap_pool = (free or paid) if scope == SCOPE_ALL else (paid or (free if scope != SCOPE_OFF else []))
    cheap = (cheap_pool or [None])[0]
    accurate = (paid or free or [None])[0]
    out: dict[str, int | None] = {}
    for t in CHEAP_TASKS:
        out[t] = getattr(cheap, "id", None)
    for t in ACCURACY_TASKS:
        out[t] = getattr(accurate, "id", None)
    if scope == SCOPE_ALL:
        # The owner's decision: the free tier does everything. Every task leads with it, and the paid key stays in the
        # chain as the fallback, so an error or a spent quota on the free key moves the work instead of failing the student.
        for t in out:
            out[t] = getattr(cheap, "id", None)
    return out
