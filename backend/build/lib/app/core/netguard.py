"""Blocks server-side requests to private or internal addresses (SSRF), for admin-configured provider URLs."""
from __future__ import annotations
import ipaddress
import socket


def _bad(ip: str) -> bool:
    a = ipaddress.ip_address(ip.split("%")[0])
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or a.is_unspecified or (a.version == 4 and a in ipaddress.ip_network("100.64.0.0/10"))


def is_private_host(host: str) -> bool:
    """True when the host is, or resolves to, a private/loopback/link-local/reserved address. A name that does not resolve
    is not provably private, so it passes here (the request itself would fail)."""
    h = (host or "").strip("[]").lower().rstrip(".")
    if not h or h == "localhost" or h.endswith((".localhost", ".local", ".internal", ".lan", ".home.arpa")):
        return True
    try:
        return _bad(h)
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(h, None, proto=socket.IPPROTO_TCP)
    except OSError:
        return False
    return any(_bad(i[4][0]) for i in infos)
