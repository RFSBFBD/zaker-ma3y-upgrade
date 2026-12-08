from __future__ import annotations
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="MSP_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg2://postgres:postgres@localhost:5432/msp"
    secure_cookies: bool = False
    # True only when the API is reachable ONLY through the bundled nginx (which overwrites X-Forwarded-For with the real peer).
    trust_proxy: bool = False
    media_dir: str = "data/media"
    cors_origins: str = "http://localhost:5173"
    # Provider key. Absent => the app reports "AI not connected" and never fabricates output.
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.1-flash-lite"
    ai_provider: str = "gemini"            # "gemini" or "cloudflare"; nothing is called without a key
    cloudflare_api_token: str | None = None
    cloudflare_account_id: str | None = None
    cloudflare_model: str = "@cf/openai/gpt-oss-120b"
    # LAUNCH BLOCKER: must be set to a long random secret in prod. The retention policy itself is an undecided product/privacy choice.
    tombstone_secret: str = "dev-only-not-a-secret"
    ai_tier: str = "free"  # "free" | "paid": the free tier may be used by Google to improve products.


# Runtime-editable values (admin console). These are SUGGESTED defaults taken from the research File.
DEFAULT_SETTINGS: dict[str, str] = {
    "trial_days": "3",
    "trial_max_subjects": "1",
    "trial_total_recording_min": "180",
    "trial_per_recording_min": "60",
    "trial_chat_questions": "0",  # 0 = no cap
    "daily_global_budget_usd": "0",  # 0 = no cap (open for all students for now; the admin can set a cap again)
    "user_daily_budget_usd": "0",  # 0 = no cap
    "approval_cost_threshold_usd": "0.25",
    "max_llm_calls_per_run": "3",
    "max_steps_per_run": "12",
    "ai_enabled": "1",
    "ai_preset_auto": "1",        # apply the recommended split by itself as soon as a second provider exists
    "ai_preset_state": "",        # the routes the preset last wrote (JSON); empty = never applied
    "ai_router_enabled": "1",     # 1 = the router picks the key (lane + difficulty + health); 0 = the plain priority chain
    "ai_router_race_ms": "4000",  # a student's answer: if the leading key is silent this long, a second key starts the same call in parallel (0 = never race)
    "ai_router_retry_transient": "1",   # a dropped connection or a 5xx is retried once on the same key before moving on
    "ai_router_max_parallel": "4",      # independent work (the parts of one lecture) runs at most this many at a time
    "ai_router_light_chars": "2500",    # a prompt up to this size is light work: the free/local tier leads
    "ai_router_heavy_chars": "12000",   # a prompt from this size is heavy work: the paid tier leads
    "ai_daily_requests_global": "0",          # 0 = off. Hard stop for ALL students once the platform made this many model calls today (free-tier request caps)
    "ai_daily_requests_per_student": "0",
    "ai_hourly_requests_per_student": "60",   # 0 = off. Per-account abuse cap: model calls in any rolling hour
    "ai_alert_share_pct": "80",                # alert the admin once an account reaches this share of the hourly cap
    "ai_alert_burst_per_min": "20",            # alert the admin when one account makes this many calls in a single minute
    "ai_daily_tokens_per_student": "0",
    "ai_off_summary": "0",
    "ai_off_explain": "0",
    "ai_off_qa": "0",
    "ai_off_quiz": "0",
    "ai_off_flashcards": "0",
    "ai_off_concept_map": "0",
    "ai_off_video": "0",
    "ai_off_admin": "0",
    "max_upload_mb": "200",
    "max_recording_min": "240",  # longest recording accepted (each 10 minutes is one free-tier AI request)
    "dup_similarity": "0.6",  # near-duplicate block on the extracted text (0.3 to 1.0)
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
