from __future__ import annotations
import pytest

from app.core import secrets


def test_roundtrip_ciphertext_hides_key_and_needs_the_master_secret(monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    t = secrets.encrypt("sk-live-ABCDEF123456")
    assert "ABCDEF" not in t and secrets.decrypt(t) == "sk-live-ABCDEF123456"
    assert secrets.mask("sk-live-ABCDEF123456") == "••••3456" and secrets.mask("short") == "••••"
    monkeypatch.setenv("MSP_SECRET_KEY", "a-different-master-secret-2")
    with pytest.raises(secrets.SecretsUnavailable):
        secrets.decrypt(t)                                  # rotated or wrong master: refuse, never guess
    monkeypatch.delenv("MSP_SECRET_KEY")
    with pytest.raises(secrets.SecretsUnavailable):
        secrets.encrypt("x")                                # no master secret: nothing is stored in plain text
