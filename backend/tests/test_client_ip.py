"""Client address behind the Cloudflare -> Render deployment (audit H1)."""
from starlette.requests import Request

from app.api.deps import client_ip


def req(headers: dict[str, str], peer: str = "172.18.0.5") -> Request:
    return Request({"type": "http", "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
                    "client": (peer, 1234), "method": "GET", "path": "/"})


def _trust(monkeypatch, on: bool) -> None:
    from app.core import config
    monkeypatch.setattr(config.get_settings(), "trust_proxy", on)


def test_cf_connecting_ip_wins_when_trusted(monkeypatch):
    _trust(monkeypatch, True)
    assert client_ip(req({"CF-Connecting-IP": "41.33.10.5", "X-Forwarded-For": "172.70.1.1, 10.0.0.1"})) == "41.33.10.5"


def test_last_forwarded_hop_when_no_cf_header(monkeypatch):
    _trust(monkeypatch, True)
    assert client_ip(req({"X-Forwarded-For": "6.6.6.6, 41.33.10.5"})) == "41.33.10.5"   # our proxy's hop wins


def test_blank_cf_header_falls_back_to_forwarded(monkeypatch):
    _trust(monkeypatch, True)
    assert client_ip(req({"CF-Connecting-IP": "   ", "X-Forwarded-For": "41.33.10.9"})) == "41.33.10.9"


def test_nothing_forwarded_means_the_socket_peer(monkeypatch):
    _trust(monkeypatch, True)
    assert client_ip(req({})) == "172.18.0.5"


def test_untrusted_proxy_ignores_both_headers(monkeypatch):
    _trust(monkeypatch, False)
    assert client_ip(req({"CF-Connecting-IP": "1.2.3.4", "X-Forwarded-For": "1.2.3.4"})) == "172.18.0.5"
