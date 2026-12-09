"""Startup guards: production must not boot with a public secret.

`check_production_secrets` is the only thing standing between a production deployment and tombstones keyed with a
value that is printed in this repository (which is public). It is called from `get_settings()`, so every process that
touches settings runs it, including the worker. This test pins the rule so it cannot be relaxed by accident.
"""
from __future__ import annotations

import pytest

from app.core.config import Settings, check_production_secrets


def test_production_refuses_the_public_default_tombstone_secret():
    s = Settings(secure_cookies=True, tombstone_secret="dev-only-not-a-secret")
    with pytest.raises(RuntimeError):
        check_production_secrets(s)


def test_production_refuses_a_short_tombstone_secret():
    s = Settings(secure_cookies=True, tombstone_secret="x" * 23)
    with pytest.raises(RuntimeError):
        check_production_secrets(s)


def test_production_accepts_a_long_tombstone_secret():
    check_production_secrets(Settings(secure_cookies=True, tombstone_secret="k" * 24))  # must not raise


def test_local_runs_are_not_blocked_by_the_production_rule():
    check_production_secrets(Settings(secure_cookies=False, tombstone_secret="dev-only-not-a-secret"))  # must not raise
