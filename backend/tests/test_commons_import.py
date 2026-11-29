from __future__ import annotations
import pytest
from app.core import commons
from app.models import LibraryItem
from conftest import make_user
from test_library import login

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d4944415478da63fcffff3f0300050001e8bd04540000000049454e44ae426082")


def test_license_mapping_accepts_open_only():
    m = commons.map_license
    assert m("CC BY-SA 4.0") == "CC-BY-SA-4.0" and m("CC BY 3.0") == "CC-BY-3.0" and m("CC0") == "CC0-1.0" and m("Public domain") == "PD"
    for bad in ("CC BY-NC 4.0", "CC BY-ND 4.0", "CC BY-NC-SA 3.0", "All rights reserved", "Fair use", ""):
        assert m(bad) is None


def test_title_must_be_a_commons_file_and_urls_are_normalised():
    assert commons.normalise_title("https://commons.wikimedia.org/wiki/File:Heart_diagram-en.svg") == "File:Heart diagram-en.svg"
    with pytest.raises(commons.CommonsError):
        commons.normalise_title("https://evil.example/x.png")


def test_import_creates_a_draft_with_credit_and_refuses_closed_licences(db, monkeypatch):
    adm = make_user(db, phone="01277770077", role="admin"); make_user(db, phone="01277770078")
    good = {"title": "File:Heart diagram-en.svg", "source_url": "https://commons.wikimedia.org/wiki/File:Heart_diagram-en.svg", "author": "ZooFari",
            "license": "CC-BY-SA-3.0", "attribution": "ZooFari, CC BY-SA 3.0, via Wikimedia Commons", "image": PNG}
    def fake(title, client=None):
        if "bad" in title:
            raise commons.CommonsError("license_not_allowed")
        return good
    monkeypatch.setattr("app.core.commons.fetch", fake)
    c, h = login("01277770077")
    r = c.post("/api/admin/library/commons", json={"title": "File:Heart diagram-en.svg", "faculties": "*", "subjects": "anatomy"}, headers=h)
    assert r.status_code == 201 and r.json()["status"] == "draft"
    it = db.get(LibraryItem, r.json()["id"])
    assert it.status == "draft" and it.license == "CC-BY-SA-3.0" and "Wikimedia Commons" in it.attribution and it.author == "ZooFari"
    assert c.post("/api/admin/library/commons", json={"title": "File:bad.jpg"}, headers=h).status_code == 422
    cs, hs = login("01277770078")
    assert cs.post("/api/admin/library/commons", json={"title": "File:Heart diagram-en.svg"}, headers=hs).status_code in (401, 403)
    assert not any(x["id"] == it.id for x in cs.get("/api/library", headers=hs).json())     # a draft is invisible to students
