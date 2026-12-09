"""Per-type validation for the settings the admin console edits at runtime.

Every setting is stored as a string, but they are not all numbers: the OpenRouter model order is a
comma-separated list and the WhatsApp unlock number is a phone number. Validating every value with
``float()`` made those keys impossible to save, and because the console saves the whole form in one
request, a single text key also failed every other edit sent with it. Each setting is now checked
against its own type instead.
"""
from __future__ import annotations

from .config import DEFAULT_SETTINGS

# A comma-separated list of model ids, e.g. "openai/gpt-oss-120b,google/gemini-2.5-flash-lite".
LIST_SETTINGS: set[str] = {"ai_openrouter_models"}
# Free text stored as typed.
TEXT_SETTINGS: set[str] = {"whatsapp_number", "ai_preset_state"}
# The string "0" or "1".
BOOL_SETTINGS: set[str] = {
    "ai_enabled",
    "ai_openrouter_enabled",
    "ai_preset_auto",
    "ai_router_enabled",
    "ai_router_retry_transient",
    "require_phone_verification",
} | {k for k in DEFAULT_SETTINGS if k.startswith("ai_off_")}

MAX_TEXT = 2000
MAX_LIST_ITEMS = 20
MAX_LIST_ITEM = 120


class SettingValueError(ValueError):
    """The value does not fit the setting's type; ``code`` is what the console receives."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def validate_setting(key: str, value: str) -> str:
    """Return the value to store, or raise :class:`SettingValueError`."""
    if key not in DEFAULT_SETTINGS:
        raise SettingValueError(f"unknown setting {key}")
    raw = value if isinstance(value, str) else str(value)
    if key in BOOL_SETTINGS:
        if raw not in ("0", "1"):
            raise SettingValueError(f"{key} must be 0 or 1")
        return raw
    if key == "whatsapp_number":
        if raw != "" and not (raw.isascii() and raw.isdigit() and 8 <= len(raw) <= 15):
            raise SettingValueError("whatsapp_number_invalid")
        return raw
    if key in TEXT_SETTINGS:
        text = raw.strip()
        if len(text) > MAX_TEXT:
            raise SettingValueError(f"{key} too long")
        if any(ord(ch) < 32 and ch not in "\n\t" for ch in text):
            raise SettingValueError(f"{key} has control characters")
        return text
    if key in LIST_SETTINGS:
        items = [part.strip() for part in raw.split(",")]
        items = [part for part in items if part]
        if not items:
            raise SettingValueError(f"{key} is empty")
        if len(items) > MAX_LIST_ITEMS:
            raise SettingValueError(f"{key} has too many items")
        for item in items:
            if len(item) > MAX_LIST_ITEM or any(ch.isspace() for ch in item):
                raise SettingValueError(f"{key} has an invalid item")
        return ",".join(items)
    try:
        num = float(raw)
    except (TypeError, ValueError):
        raise SettingValueError(f"{key} must be a number") from None
    if num != num or num in (float("inf"), float("-inf")):
        raise SettingValueError(f"{key} must be a number")
    return raw
