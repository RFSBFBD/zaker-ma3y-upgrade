"""The admin console saves settings as strings, and they are not all numbers.

A single text key (the OpenRouter model order, the WhatsApp unlock number) used to fail the whole
save with "must be a number", so the admin could not change those settings at all and every other
edit sent in the same request was lost with them.
"""
import pytest

from app.core.setting_types import SettingValueError, validate_setting


@pytest.mark.parametrize("value", ["0.05", "3", "0", "-1", "12000"])
def test_number_setting_accepts_a_number(value):
    assert validate_setting("daily_global_budget_usd", value) == value


@pytest.mark.parametrize("value", ["", "abc", "1,2", "nan", "inf", "-inf"])
def test_number_setting_rejects_anything_else(value):
    with pytest.raises(SettingValueError):
        validate_setting("daily_global_budget_usd", value)


@pytest.mark.parametrize("value", ["0", "1"])
def test_flag_setting_accepts_zero_or_one(value):
    assert validate_setting("ai_openrouter_enabled", value) == value
    assert validate_setting("ai_off_summary", value) == value


@pytest.mark.parametrize("value", ["2", "true", "", "0.5"])
def test_flag_setting_rejects_anything_else(value):
    with pytest.raises(SettingValueError):
        validate_setting("ai_openrouter_enabled", value)


def test_model_list_is_stored_as_a_list():
    assert (
        validate_setting("ai_openrouter_models", " openai/gpt-oss-120b , deepseek/deepseek-v4-flash ")
        == "openai/gpt-oss-120b,deepseek/deepseek-v4-flash"
    )


@pytest.mark.parametrize("value", ["", " , , ", "openai/gpt oss", "a" * 200])
def test_model_list_rejects_a_bad_entry(value):
    with pytest.raises(SettingValueError):
        validate_setting("ai_openrouter_models", value)


def test_whatsapp_number_still_checked():
    assert validate_setting("whatsapp_number", "") == ""
    assert validate_setting("whatsapp_number", "201509986867") == "201509986867"
    with pytest.raises(SettingValueError):
        validate_setting("whatsapp_number", "20-150-998")


def test_free_text_is_kept():
    assert validate_setting("ai_preset_state", '{"routes": {}}') == '{"routes": {}}'


def test_unknown_setting_is_rejected():
    with pytest.raises(SettingValueError):
        validate_setting("not_a_setting", "1")
