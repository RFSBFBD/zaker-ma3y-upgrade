from __future__ import annotations
import socket
import pytest
from pypdf import PdfWriter
from app.core import netguard
from app.lectures import convert


def _pdf(path, pages: int):
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(100, 100)
    with open(path, "wb") as f:
        w.write(f)


def test_pdf_page_cap_refuses_before_reading_pages(tmp_path):
    p = tmp_path / "big.pdf"; _pdf(p, convert.MAX_PDF_PAGES + 1)
    with pytest.raises(convert.ConversionError) as e:
        convert.pdf_to_md(str(p), True)
    assert e.value.code == "pdf_too_many_pages"


def test_pdf_text_cap_and_cheap_image_detection(tmp_path, monkeypatch):
    from test_lifecycle import _mixed_pdf
    p = tmp_path / "m.pdf"; p.write_bytes(_mixed_pdf())
    r = convert.pdf_to_md(str(p), True)
    assert r.image_pages == [2] and "Zorb" in r.md                       # the image page is found without decoding the image
    monkeypatch.setattr(convert, "MAX_PDF_CHARS", 10)
    with pytest.raises(convert.ConversionError) as e:
        convert.pdf_to_md(str(p), True)
    assert e.value.code == "pdf_too_much_text"


def test_garbage_and_limit_errors_become_a_clean_unreadable_error(tmp_path):
    p = tmp_path / "g.pdf"; p.write_bytes(b"%PDF-1.4\n" + b"\x00\xff" * 500)
    with pytest.raises(convert.ConversionError) as e:
        convert.pdf_to_md(str(p), True)
    assert e.value.code in ("pdf_unreadable", "no_text_layer")


def test_private_hosts_are_detected(monkeypatch):
    for h in ("localhost", "127.0.0.1", "10.0.0.5", "192.168.1.1", "169.254.169.254", "[::1]", "::ffff:127.0.0.1", "100.64.0.1", "db.internal", "0.0.0.0"):
        assert netguard.is_private_host(h), h
    assert not netguard.is_private_host("8.8.8.8")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("10.1.2.3", 0))])
    assert netguard.is_private_host("looks-public.example.com")           # a public-looking name that resolves to a private address (DNS trick)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("93.184.216.34", 0))])
    assert not netguard.is_private_host("api.example.com")
    def boom(*a, **k): raise socket.gaierror
    monkeypatch.setattr(socket, "getaddrinfo", boom)
    assert not netguard.is_private_host("does-not-resolve.example")


def test_admin_provider_url_that_resolves_private_is_refused(db, monkeypatch):
    from conftest import make_user
    from test_library import login
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    make_user(db, phone="01277770082", role="admin")
    c, h = login("01277770082")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: [(2, 1, 6, "", ("169.254.169.254", 0))])
    r = c.post("/api/admin/ai/providers", json={"name": "ssrf-test-1", "kind": "openai_compat", "base_url": "https://sneaky.example.com/v1", "model": "m", "key": "k" * 20, "daily_usd": 1.0}, headers=h)
    assert r.status_code == 422 and "base_url_private_host" in r.text
    from app.orchestration.provider import OpenAICompatProvider
    with pytest.raises(ValueError):
        OpenAICompatProvider("k", "https://sneaky.example.com/v1", "m")


def test_decompression_bomb_is_refused_cleanly(tmp_path):
    import zlib
    bomb = zlib.compress(b"0 " * 20_000_000, 9)            # ~40 MB once decompressed, a few dozen KB on disk
    assert len(bomb) < 200_000
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents 4 0 R >>", None]
    out, offs = bytearray(b"%PDF-1.4\n"), []
    for i, o in enumerate(objs, 1):
        offs.append(len(out)); out += f"{i} 0 obj\n".encode()
        out += (b"<< /Filter /FlateDecode " + f"/Length {len(bomb)} >>\nstream\n".encode() + bomb + b"\nendstream") if o is None else o
        out += b"\nendobj\n"
    x = len(out); out += f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode()
    for off in offs: out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<< /Root 1 0 R /Size {len(objs)+1} >>\nstartxref\n{x}\n%%EOF\n".encode()
    p = tmp_path / "bomb.pdf"; p.write_bytes(bytes(out))
    with pytest.raises(convert.ConversionError) as e:
        convert.pdf_to_md(str(p), True)
    assert e.value.code in ("pdf_unreadable", "pdf_too_much_text", "no_text_layer")
