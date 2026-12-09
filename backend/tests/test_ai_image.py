from __future__ import annotations
import base64
import httpx
import pytest
from sqlalchemy import select
from app.api import library as lib
from app.core import aiimage, secrets
from app.models import AiProviderRow, LedgerEntry, LibraryItem
from conftest import make_user
from test_library import login

JPEG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffdb004300080606070605080707070909080a0c140d0c0b0b0c1912130f141d1a1f1e1d1a1c1c20242e2720222c231c1c2837292c30313434341f27393d38323c2e333432ffc0000b080001000101011100ffc4001f0000010501010101010100000000000000000102030405060708090a0bffda0008010100003f00d2cf20ffd9")
ACCT = "0123456789abcdef0123456789abcdef"


def client(status=200, calls=None):
    def h(req: httpx.Request):
        if calls is not None:
            calls.append(req)
        return httpx.Response(status, json={"result": {"image": base64.b64encode(JPEG).decode()}, "success": True})
    return httpx.Client(transport=httpx.MockTransport(h))


def test_generate_validates_and_maps_errors():
    calls: list = []
    assert aiimage.generate("a heart", ACCT, "tok", client(200, calls)) == JPEG
    assert ACCT in str(calls[0].url) and calls[0].headers["authorization"] == "Bearer tok" and b"no text" in calls[0].content
    for st, code in ((401, "auth"), (429, "quota"), (500, "provider_error")):
        with pytest.raises(aiimage.AiImageError) as e: aiimage.generate("x", ACCT, "tok", client(st))
        assert e.value.code == code
    with pytest.raises(aiimage.AiImageError): aiimage.generate("x", "../etc", "tok", client())      # the id goes into the URL path
    with pytest.raises(aiimage.AiImageError): aiimage.generate("x", ACCT, "", client())


def test_admin_draws_a_labelled_draft_with_a_daily_cap_and_students_cannot(db, monkeypatch):
    monkeypatch.setenv("MSP_SECRET_KEY", "master-secret-for-tests-1")
    make_user(db, phone="01277770079", role="admin"); make_user(db, phone="01277770080")
    row = AiProviderRow(name="cf-img-test", kind="cloudflare", account_id=ACCT, key_enc=secrets.encrypt("tok"), enabled=True); db.add(row); db.commit()
    try:
        monkeypatch.setattr(lib, "aiimage_client", lambda: client())
        monkeypatch.setattr(lib, "AI_DAILY_CAP", len(db.scalars(select(LibraryItem).where(LibraryItem.license == "AI-GENERATED")).all()) + 2)
        c, h = login("01277770079")
        body = {"prompt": "a stylised four-chamber heart", "title": "Heart (AI)", "subjects": "anatomy"}
        r = c.post("/api/admin/library/ai-image", json=body, headers=h)
        assert r.status_code == 201, r.text
        j = r.json()
        assert j["status"] == "draft" and j["ai_generated"] and j["license_name"] == "AI-generated, not medically accurate" and "not medically accurate" in j["attribution"]
        led = db.scalars(select(LedgerEntry).where(LedgerEntry.kind == "image")).all()
        assert led and all(e.cost_usd == 0.0 for e in led), "an image is booked like any other model call"
        assert c.post("/api/admin/library/ai-image", json=body, headers=h).status_code == 201
        assert c.post("/api/admin/library/ai-image", json=body, headers=h).status_code == 429            # daily cap
        assert c.post("/api/admin/library/ai-image", json={**body, "prompt": "x"}, headers=h).status_code == 422
        cs, hs = login("01277770080")
        assert cs.post("/api/admin/library/ai-image", json=body, headers=hs).status_code in (401, 403)
        assert not any(x["id"] == j["id"] for x in cs.get("/api/library", headers=hs).json())              # not visible until the admin publishes
        assert c.post(f"/api/admin/library/{j['id']}/publish", headers=h).json()["ai_generated"]
        assert any(x["id"] == j["id"] and x["ai_generated"] for x in cs.get("/api/library", headers=hs).json())
    finally:
        db.rollback()
        db.delete(db.get(AiProviderRow, row.id)); db.commit()
