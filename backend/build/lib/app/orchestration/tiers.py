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

# One line to flip, nothing else changes: when this is False no student content goes to the free tier, and the bulk tasks
# move to the paid tier with the free one left as a fallback only. Set by the owner's decision, not by the code.
FREE_TIER_FOR_STUDENT_CONTENT = True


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


def recommended(rows) -> dict[str, int | None]:
    """task -> provider id, in the admin's own priority order. The first provider of each tier wins that tier."""
    ordered = sorted(rows, key=lambda r: (getattr(r, "priority", 100) or 100, r.id))
    free = [r for r in ordered if tier_of(r) == 1]
    paid = [r for r in ordered if tier_of(r) == 2]
    cheap_pool = (free or paid) if FREE_TIER_FOR_STUDENT_CONTENT else (paid or free)
    cheap = (cheap_pool or [None])[0]
    accurate = (paid or free or [None])[0]
    out: dict[str, int | None] = {}
    for t in CHEAP_TASKS:
        out[t] = getattr(cheap, "id", None)
    for t in ACCURACY_TASKS:
        out[t] = getattr(accurate, "id", None)
    return out
