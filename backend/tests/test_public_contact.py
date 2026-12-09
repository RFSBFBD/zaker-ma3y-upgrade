"""The support number the landing page shows comes from the admin setting, not from the build.

One source means changing the number is a settings change, not a rebuild, and the landing cannot drift away from the
number the lock card and the phone-confirmation card already read.
"""
from __future__ import annotations
from fastapi.testclient import TestClient

from app.core.settings_store import set_setting
from app.main import app


def test_public_contact_reads_the_admin_setting(db):
    set_setting(db, "whatsapp_number", "201509986867")
    db.commit()
    r = TestClient(app).get("/api/public/contact")
    assert r.status_code == 200
    assert r.json() == {"whatsapp_number": "201509986867"}


def test_public_contact_is_empty_when_no_number_is_set(db):
    r = TestClient(app).get("/api/public/contact")
    assert r.status_code == 200 and r.json()["whatsapp_number"] == ""
