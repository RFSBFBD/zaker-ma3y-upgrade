from __future__ import annotations
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MSP_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/msp"
    secure_cookies: bool = False
    # True only when the API is reachable ONLY through the bundled nginx (which overwrites X-Forwarded-For with the real peer).
    trust_proxy: bool = False
    # Shared secret the Pages bridge sends with the real client IP. Empty => the bridge header is ignored.
    proxy_secret: str = ""
    # Forwarded client-IP headers are read only when the socket peer is one of these networks. Without that
    # check, anyone who reaches the API directly (the Render URL is public) could send their own
    # CF-Connecting-IP and choose their own rate-limit key, which is the same as having no IP limit.
    # Cloudflare's published ranges (cloudflare.com/ips-v4 and /ips-v6, read 2026-12-08) plus loopback and
    # private networks for the bundled nginx, Docker and local runs.
    trusted_proxy_cidrs: str = (
        "173.245.48.0/20,103.21.244.0/22,103.22.200.0/22,103.31.4.0/22,141.101.64.0/18,108.162.192.0/18,"
        "190.93.240.0/20,188.114.96.0/20,197.234.240.0/22,198.41.128.0/17,162.158.0.0/15,104.16.0.0/13,"
        "104.24.0.0/14,172.64.0.0/13,131.0.72.0/22,"
        "2400:cb00::/32,2606:4700::/32,2803:f800::/32,2405:b500::/32,2405:8100::/32,2a06:98c0::/29,2c0f:f248::/32,"
        "127.0.0.0/8,::1/128,10.0.0.0/8,172.16.0.0/12,192.168.0.0/16,fc00::/7"
    )
    media_dir: str = "data/media"
    cors_origins: str = "http://localhost:5173"
    # Provider key. Absent => the app reports "AI not connected" and never fabricates output.
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.1-flash-lite"
    ai_provider: str = "cloudflare"        # "cloudflare" (free tier) or "gemini"; anything else is an explicit admin choice,
                                           # never a default. Nothing is called without a key.
    cloudflare_api_token: str | None = None
    cloudflare_account_id: str | None = None
    cloudflare_model: str = "@cf/openai/gpt-oss-120b"
    # LAUNCH BLOCKER: must be set to a long random secret in prod. The retention policy itself is an undecided product/privacy choice.
    tombstone_secret: str = "dev-only-not-a-secret"
    ai_tier: str = "free"  # "free" | "paid": the free tier may be used by Google to improve products.


# The largest request body Cloudflare will proxy. Production serves /api through a Cloudflare Pages Function
# (web/functions/api/[[path]].js), so anything above this is refused at the edge with a Cloudflare error page
# before it ever reaches FastAPI: the student sees a generic failure and no application error. Every upload
# ceiling the app offers must stay at or below this number.
EDGE_MAX_UPLOAD_MB = 100


# Runtime-editable values (admin console). These are SUGGESTED defaults taken from the research File.
DEFAULT_SETTINGS: dict[str, str] = {
    "trial_days": "3",
    "trial_max_subjects": "1",
    "trial_total_recording_min": "180",
    "trial_per_recording_min": "60",
    "trial_chat_questions": "0",  # 0 = no cap
    # A cap, not a usage target: one question costs about 0.0002 USD, so 2.00 for the whole platform and 0.10 for one
    # student are safety ceilings. They stop a loop or a runaway retry from draining the account (that happened on
    # 2026-12-09: the balance hit zero and every call surfaced as provider_error), and no real student reaches them.
    # 0 still means "no cap" for anyone who sets it back.
    "daily_global_budget_usd": "2.0",          # 0 = no paid spending at all (free calls still pass). Missing or unreadable = 0.
    "user_daily_budget_usd": "0.10",          # 0 = no paid spending for that student. Missing or unreadable = 0.
    "approval_cost_threshold_usd": "0.25",
    "max_llm_calls_per_run": "3",
    "max_steps_per_run": "12",
    "ai_enabled": "1",
    # Who may see a free tier: "all" = everywhere (the owner's decision, 2026-12-09: «الموديل خليه يعمل كل حاجة»),
    # "general_only" = only work that carries no real student content, "off" = never. The guarantee that makes "all" safe
    # is the provider we pick (its written terms say it does not train on the data), not this switch; the switch is there
    # for the admin to tighten the rule without a deploy.
    "ai_free_scope": "all",
    "ai_preset_auto": "1",        # apply the recommended split by itself as soon as a second provider exists
    "ai_preset_state": "",        # the routes the preset last wrote (JSON); empty = never applied
    "ai_router_enabled": "1",     # 1 = the router picks the key (lane + difficulty + health); 0 = the plain priority chain
    "ai_router_race_ms": "4000",  # a student's answer: if the leading key is silent this long, a second key starts the same call in parallel (0 = never race)
    "ai_router_retry_transient": "1",   # a dropped connection or a 5xx is retried once on the same key before moving on
    "ai_router_max_parallel": "4",      # independent work (the parts of one lecture) runs at most this many at a time
    "ai_router_max_inflight_per_key": "4",  # a key already carrying this many calls goes behind every key that is not (0 = no cap)
    "ai_distribution": "0",       # 0 = the ordered chain (primary first). 1 = smooth weighted round-robin over every
                                  # routeable key, in proportion to weight x quality. Closed until the owner turns it on.
    "monthly_global_budget_usd": "0",  # 0 = no paid spending at all for the month; missing or unreadable = 0.
    "ai_router_light_chars": "2500",    # a prompt up to this size is light work: the free/local tier leads
    "ai_router_heavy_chars": "12000",   # a prompt from this size is heavy work: the paid tier leads
    # OpenRouter: one key from the environment (OPENROUTER_API_KEY) and many vendors behind it. The list below is the
    # model order, and the first model that can serve the request wins. Changing the model is this setting, not a deploy.
    "ai_openrouter_enabled": "0",   # 0 = OpenRouter is off. It is the one provider here that can spend real credit
                                  # (a paid key in OPENROUTER_API_KEY, or a ":free" model that stops being free), so the
                                  # path stays closed unless an admin writes "1" deliberately. Both the registry and the
                                  # env-key fallback in get_provider() read this setting.
    "ai_openrouter_models": "openai/gpt-oss-120b,google/gemini-2.5-flash-lite,deepseek/deepseek-v4-flash",
    "ai_daily_requests_global": "0",          # 0 = off. Hard stop for ALL students once the platform made this many model calls today (free-tier request caps)
    "ai_daily_requests_per_student": "0",
    "ai_hourly_requests_per_student": "60",   # 0 = off. Per-account abuse cap: model calls in any rolling hour
    "ai_alert_share_pct": "80",                # alert the admin once an account reaches this share of the hourly cap
    "ai_alert_burst_per_min": "20",            # alert the admin when one account makes this many calls in a single minute
    "ai_daily_calls_per_student": "40",        # ONE cap on every model call of the Cairo day, all kinds together. 0 = off
    "ai_daily_tokens_per_student": "0",
    "ai_off_summary": "0",
    "ai_off_explain": "0",
    "ai_off_qa": "0",
    "ai_off_quiz": "0",
    "ai_off_flashcards": "0",
    "ai_off_concept_map": "0",
    "ai_off_video": "0",
    "ai_off_admin": "0",
    "ai_off_convert": "0",   # lecture conversion (photo OCR, audio transcription): its own switch, so a summary switch cannot stop uploads
    "max_upload_mb": str(EDGE_MAX_UPLOAD_MB),  # the edge decides this ceiling, not taste: see EDGE_MAX_UPLOAD_MB
    "max_recording_min": "240",  # longest recording accepted (each 10 minutes is one free-tier AI request)
    "dup_similarity": "0.85",  # when the "looks like another lecture" note appears (0.3 to 1.0); it never blocks
    "default_quota_mb": "50",
    "temp_quota_mb": "400",
    "failed_retention_hours": "24",
    "abandoned_upload_hours": "1",
    "require_phone_verification": "1",  # 1 = every new signup waits for the admin (Allow, or a code sent by hand over WhatsApp); 0 = off
    "whatsapp_number": "",  # launch-blocking: no default. The admin must set the real unlock number (digits, country code first).
}

def check_production_secrets(s: Settings) -> None:
    """Fail closed: with secure cookies on (production) the HMAC key for deleted-account tombstones must not be the public default."""
    if s.secure_cookies and (s.tombstone_secret == "dev-only-not-a-secret" or len(s.tombstone_secret) < 24):
        raise RuntimeError("MSP_TOMBSTONE_SECRET must be set to a random secret of 24+ chars in production")


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
        check_production_secrets(_settings)
    return _settings
