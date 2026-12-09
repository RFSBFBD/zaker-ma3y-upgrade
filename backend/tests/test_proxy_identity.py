"""Who counts as the client address.

Cloudflare rewrites cf-connecting-ip at Render's edge to the Pages worker's own egress address, so on the
live site every student would otherwise share one rate-limit key. The bridge therefore names the student's
address itself and proves it is the bridge with a shared secret; a direct caller cannot do either.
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


def test_bridge_secret_names_the_student(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(x_proxy_secret=SECRET, x_client_ip="41.33.10.7", cf_connecting_ip=CF_EGRESS)
    assert client_ip(r) == "41.33.10.7"


def test_without_the_secret_the_previous_behaviour_is_kept(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(x_client_ip="41.33.10.7", cf_connecting_ip=CF_EGRESS)      # no secret at all
    assert client_ip(r) == CF_EGRESS


def test_a_wrong_secret_is_ignored(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(x_proxy_secret="c" * 40, x_client_ip="41.33.10.7", cf_connecting_ip=CF_EGRESS)
    assert client_ip(r) == CF_EGRESS


def test_no_secret_configured_ignores_the_header(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", None)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(x_proxy_secret="", x_client_ip="41.33.10.7", cf_connecting_ip=CF_EGRESS)
    assert client_ip(r) == CF_EGRESS


def test_a_direct_caller_without_the_secret_cannot_choose_its_key(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(peer="8.8.8.8", x_client_ip="41.33.10.7", cf_connecting_ip="1.2.3.4", x_forwarded_for="1.2.3.4")
    assert client_ip(r) == "8.8.8.8"                                  # its own socket peer, not the header


def test_a_broken_claim_falls_back_instead_of_500(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    monkeypatch.setattr(config.get_settings(), "trust_proxy", True)
    r = req(x_proxy_secret=SECRET, x_client_ip="not-an-ip", cf_connecting_ip=CF_EGRESS)
    assert client_ip(r) == CF_EGRESS


def test_ipv6_is_normalised(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "proxy_secret", SECRET)
    r = req(x_proxy_secret=SECRET, x_client_ip="2001:0DB8:0000::0001")
    assert client_ip(r) == "2001:db8::1"
