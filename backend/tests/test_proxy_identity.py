"""Who counts as the client address, and who is allowed to say so.

The Pages bridge names the student's address in a header of its own and proves it is the bridge with a
shared secret. Cloudflare rewrites cf-connecting-ip at Render's edge to the worker's own egress address,
so that header alone put every student of the live site in one rate-limit bucket. A direct caller cannot
use the bridge header, because it cannot produce the secret.
"""
from __future__ import annotations
from starlette.requests import Request
from app.core import config
from app.api.deps import client_ip

SECRET = "b" * 40
CF_EGRESS = "2a06:98c0:3600::103"


def req(peer="10.25.115.217", **headers):
    hs = [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()]
    return Request({"type": "http", "headers": hs, "client": (peer, 1234), "method": "GET", "path": "/"})


def test_the_bridge_names_the_student(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(x_nibras_proxy_secret=SECRET, x_nibras_client_ip="41.33.10.7", cf_connecting_ip=CF_EGRESS)
    assert client_ip(r) == "41.33.10.7"


def test_a_wrong_secret_is_ignored(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(x_nibras_proxy_secret="c" * 40, x_nibras_client_ip="41.33.10.7", cf_connecting_ip=CF_EGRESS)
    assert client_ip(r) == CF_EGRESS          # the old path, not the claim


def test_no_secret_configured_ignores_the_header(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", "")
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(x_nibras_proxy_secret="", x_nibras_client_ip="41.33.10.7", cf_connecting_ip=CF_EGRESS)
    assert client_ip(r) == CF_EGRESS


def test_a_direct_caller_cannot_choose_its_key(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(peer="8.8.8.8", x_nibras_client_ip="41.33.10.7", x_forwarded_for="1.2.3.4", cf_connecting_ip="1.2.3.4")
    assert client_ip(r) == "8.8.8.8"          # its own socket peer, not the header


def test_without_trust_proxy_the_headers_are_ignored(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", False)
    r = req(x_nibras_proxy_secret=SECRET, x_nibras_client_ip="41.33.10.7")
    assert client_ip(r) == "10.25.115.217"    # the socket peer
