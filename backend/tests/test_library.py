from __future__ import annotations
import base64
from pathlib import Path
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.main import app
from app.models import AuditLog, LibraryItem, NoteImage, User
from app.lectures import storage
from conftest import make_user

PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==")
GLB = Path(__file__).parent.joinpath("fixtures", "kidney.glb").read_bytes()   # right kidney, BodyParts3D, CC BY-SA 2.1 Japan


def login(phone):
    c = TestClient(app)
    me = c.post("/api/auth/login", json={"phone": phone, "password": "password123"}).json()
    return c, {"x-csrf-token": me["csrf"]}


FORM = dict(faculties="pharmacy", subjects="anatomy", topic="كلى", title="كلية يمنى", title_en="Right kidney", source_url="https://dbarchive.biosciencedbc.jp/en/bodyparts3d/lic.html",
            author="Life Science Integrated Database Center", license="CC-BY-4.0",
            attribution="BodyParts3D, Copyright 2008 DBCLS, CC BY 4.0")


def add(ac, h, model=True, **over):
    files = {"preview": ("p.png", PNG, "image/png")}
    if model:
        files["model"] = ("m.glb", GLB, "model/gltf-binary")
    return ac.post("/api/admin/library", data={**FORM, **over}, files=files, headers=h)


def test_item_needs_open_licence_credit_https_source_and_real_files(db):
    make_user(db, phone="01210000001", role="admin")
    ac, h = login("01210000001")
    assert add(ac, h, license="CC-BY-NC-4.0").status_code == 422
    assert add(ac, h, license="all-rights-reserved").status_code == 422
    assert add(ac, h, attribution="").json()["detail"] == "attribution_required"     # CC BY-SA needs a credit line
    assert add(ac, h, source_url="http://example.com/x").json()["detail"] == "source_url_must_be_https"
    assert add(ac, h, author=" ").status_code == 422
    assert add(ac, h, faculties="nope").json()["detail"] == "bad_faculty"
    bad = ac.post("/api/admin/library", data=FORM, files={"preview": ("p.png", b"not an image", "image/png")}, headers=h)
    assert bad.status_code == 415
    badm = ac.post("/api/admin/library", data=FORM, files={"preview": ("p.png", PNG, "image/png"), "model": ("m.glb", b"glTF" + b"\0" * 40, "x")}, headers=h)
    assert badm.status_code == 415 and badm.json()["detail"] == "unsupported_model"
    r = add(ac, h)
    assert r.status_code == 201 and r.json()["status"] == "draft" and r.json()["kind"] == "model3d"
    cc0 = add(ac, h, model=False, license="CC0-1.0", attribution="")
    assert cc0.status_code == 201 and cc0.json()["kind"] == "image"


def test_draft_hidden_publish_scoped_to_faculty_and_review_recorded(db):
    a = make_user(db, phone="01210000002", role="admin")
    make_user(db, phone="01210000003", faculty="pharmacy")
    make_user(db, phone="01210000004", faculty="dentistry")
    ac, h = login("01210000002"); pc, ph = login("01210000003"); dc, dh = login("01210000004")
    iid = add(ac, h).json()["id"]
    assert pc.get("/api/library").json() == []
    assert pc.get(f"/api/library/{iid}/preview").status_code == 404 and pc.get(f"/api/library/{iid}/model").status_code == 404
    pub = ac.post(f"/api/admin/library/{iid}/publish", headers=h).json()
    assert pub["status"] == "published" and pub["reviewed_by"] == a.id and pub["reviewed_at"]
    lst = pc.get("/api/library").json()
    assert [x["id"] for x in lst] == [iid] and lst[0]["attribution"].startswith("BodyParts3D") and "status" not in lst[0]
    assert pc.get(f"/api/library/{iid}/model").content == GLB
    assert pc.get(f"/api/library/{iid}/preview").headers["content-type"] == "image/png"
    assert dc.get("/api/library").json() == [] and dc.get(f"/api/library/{iid}/preview").status_code == 404   # another faculty
    shared = add(ac, h, faculties="pharmacy,dentistry", subjects="anatomy,histology", title="مشترك").json()["id"]
    ac.post(f"/api/admin/library/{shared}/publish", headers=h)
    assert shared in [x["id"] for x in dc.get("/api/library").json()] and shared in [x["id"] for x in pc.get("/api/library").json()]
    assert [x["id"] for x in dc.get("/api/library?subject=histology").json()] == [shared] and dc.get("/api/library?subject=pharmacology").json() == []
    assert add(ac, h, faculties="*,pharmacy").status_code == 422 and add(ac, h, subjects="Bad Tag!").status_code == 422
    allf = add(ac, h, faculties="*", title="رسم عام").json()["id"]
    ac.post(f"/api/admin/library/{allf}/publish", headers=h)
    assert allf in [x["id"] for x in dc.get("/api/library").json()] and iid not in [x["id"] for x in dc.get("/api/library").json()]
    ac.post(f"/api/admin/library/{iid}/retire", headers=h)
    assert pc.get(f"/api/library/{iid}/preview").status_code == 404
    assert {"library_created", "library_published", "library_retired"} <= {x.action for x in db.scalars(select(AuditLog))}


def test_student_cannot_manage_library(db):
    make_user(db, phone="01210000005", role="admin")
    make_user(db, phone="01210000006")
    ac, h = login("01210000005"); sc, sh = login("01210000006")
    iid = add(ac, h).json()["id"]
    assert sc.post("/api/admin/library", data=FORM, files={"preview": ("p.png", PNG, "image/png")}, headers=sh).status_code in (401, 403)
    assert sc.post(f"/api/admin/library/{iid}/publish", headers=sh).status_code in (401, 403)
    assert sc.delete(f"/api/admin/library/{iid}", headers=sh).status_code in (401, 403)
    assert sc.get("/api/admin/library").status_code in (401, 403)


def test_insert_copies_picture_with_credit_counts_toward_quota_and_survives_retire(db):
    make_user(db, phone="01210000007", role="admin")
    s = make_user(db, phone="01210000008")
    ac, h = login("01210000007"); sc, sh = login("01210000008")
    iid = add(ac, h).json()["id"]
    note = sc.post("/api/notes", json={"title": "ن", "body": "x"}, headers=sh).json()
    assert sc.post(f"/api/notes/{note['id']}/library/{iid}", headers=sh).status_code == 404          # still a draft
    ac.post(f"/api/admin/library/{iid}/publish", headers=h)
    before = storage.usage(db, s.id)["derived_bytes"]
    r = sc.post(f"/api/notes/{note['id']}/library/{iid}", headers=sh)
    assert r.status_code == 201
    im = r.json()["images"][0]
    assert im["kind"] == "sticker" and im["attribution"].startswith("BodyParts3D") and im["bytes"] == len(PNG)
    db.expire_all()
    assert storage.usage(db, s.id)["derived_bytes"] == before + len(PNG)
    ac.post(f"/api/admin/library/{iid}/retire", headers=h)
    ac.delete(f"/api/admin/library/{iid}", headers=h)
    assert sc.get(im["url"]).content == PNG                       # the student's own copy stays
    other = make_user(db, phone="01210000009")
    oc, oh = login("01210000009")
    on = oc.post("/api/notes", json={"title": "n", "body": ""}, headers=oh).json()
    assert oc.post(f"/api/notes/{note['id']}/library/{iid}", headers=oh).status_code == 404
    assert oc.post(f"/api/notes/{on['id']}/library/{iid}", headers=oh).status_code == 404


def test_insert_respects_quota_and_image_limit(db):
    make_user(db, phone="01210000010", role="admin")
    s = make_user(db, phone="01210000011")
    ac, h = login("01210000010"); sc, sh = login("01210000011")
    iid = add(ac, h, model=False).json()["id"]
    ac.post(f"/api/admin/library/{iid}/publish", headers=h)
    note = sc.post("/api/notes", json={"title": "ن", "body": ""}, headers=sh).json()
    for _ in range(10):
        assert sc.post(f"/api/notes/{note['id']}/library/{iid}", headers=sh).status_code == 201
    assert sc.post(f"/api/notes/{note['id']}/library/{iid}", headers=sh).json()["detail"] == "too_many_images"
    n2 = sc.post("/api/notes", json={"title": "٢", "body": ""}, headers=sh).json()
    s.quota_bytes = storage.usage(db, s.id)["derived_bytes"] + 1
    db.commit()
    assert sc.post(f"/api/notes/{n2['id']}/library/{iid}", headers=sh).json()["detail"] == "quota_exceeded"


def test_new_faculties_registered_and_scoped():
    from app.faculties.registry import FACULTIES
    for f in ("nursing", "veterinary", "agriculture", "education-biology"):
        assert f in FACULTIES and FACULTIES[f].name_ar and not FACULTIES[f].free_text_name
    assert "engineering" not in FACULTIES and list(FACULTIES)[-1] == "other-medical"


def test_builtin_pack_loads_as_draft_and_is_idempotent(db):
    from app.library_pack import load_pack, ROOT
    import json
    n = len(json.loads((ROOT / "manifest.json").read_text("utf-8"))["items"])
    assert load_pack(db) == {"created": n, "updated": 0, "unchanged": 0}
    assert load_pack(db) == {"created": 0, "updated": 0, "unchanged": n}
    from app.models import LibraryItem
    items = db.query(LibraryItem).filter(LibraryItem.pack_key.isnot(None)).all()
    assert len(items) == n and all(i.status == "draft" and i.attribution for i in items)
    # BodyParts3D is CC BY 4.0: the notice of 26 Nov 2026 supersedes the CC BY-SA 2.1 Japan headers still in some
    # distributed OBJ files, and the credit line is the one the notice asks for.
    bp3d = [i for i in items if i.pack_key.startswith("bp3d-")]
    assert bp3d and all(i.license == "CC-BY-4.0" and i.model and i.model[:4] == b"glTF" for i in bp3d)
    # The package's exact credit line: the plain notice sentence plus what was done to the files.
    assert all(i.attribution.startswith("BodyParts3D, Copyright 2008 DBCLS") and "CC BY 4.0" in i.attribution
               for i in bp3d)
    soil = next(i for i in items if i.pack_key == "nrcs-soil-profile-iowa")          # first agriculture item: image only, public domain, credited
    assert soil.kind == "image" and soil.model is None and soil.license == "PD" and soil.faculties == ["agriculture"] and "Lynn Betts" in soil.attribution
    assert sum(len(i.model or b"") + len(i.preview) for i in items) < 1_000_000
    items[0].status = "published"; db.commit()           # a reviewer publishes one
    assert load_pack(db)["unchanged"] == n and db.get(LibraryItem, items[0].id).status == "published"
    items[0].pack_hash = "stale"; db.commit()            # a changed pack version sends it back to draft
    assert load_pack(db)["updated"] == 1 and db.get(LibraryItem, items[0].id).status == "draft"


def test_pack_rejects_bad_licence(db, tmp_path):
    import json, shutil
    from app.library_pack import load_pack, ROOT, PackError
    shutil.copytree(ROOT, tmp_path / "p")
    m = json.loads((tmp_path / "p/manifest.json").read_text("utf-8")); m["items"][0]["license"] = "CC-BY-NC-4.0"
    (tmp_path / "p/manifest.json").write_text(json.dumps(m))
    import pytest
    with pytest.raises(PackError):
        load_pack(db, tmp_path / "p")


def test_sticker_layout_is_clamped_private_and_sticker_only(db):
    make_user(db, phone="01210000011", role="admin")
    make_user(db, phone="01210000012", faculty_id="pharmacy")
    make_user(db, phone="01210000013", faculty_id="pharmacy")
    ac, ah = login("01210000011")
    iid = add(ac, ah).json()["id"]
    ac.post(f"/api/admin/library/{iid}/publish", headers=ah)
    pc, ph = login("01210000012")
    n = pc.post("/api/notes", json={"title": "t", "body": "b"}, headers=ph).json()
    card = pc.post(f"/api/notes/{n['id']}/library/{iid}", headers=ph).json()
    st = card["images"][0]
    assert st["kind"] == "sticker" and st["layout"] == {"x": 0.5, "y": 0.5, "scale": 1.0, "rot": 0.0}
    r = pc.patch(f"/api/notes/{n['id']}/images/{st['id']}/layout", json={"x": 2, "y": -1, "scale": 99, "rot": 190}, headers=ph)
    assert r.json()["images"][0]["layout"] == {"x": 1.0, "y": 0.0, "scale": 3.0, "rot": -170.0}
    oc, oh = login("01210000013")
    assert oc.patch(f"/api/notes/{n['id']}/images/{st['id']}/layout", json={"x": .1, "y": .1, "scale": 1, "rot": 0}, headers=oh).status_code == 404
    up = pc.post(f"/api/notes/{n['id']}/images", data={"kind": "image"}, files={"file": ("a.png", PNG, "image/png")}, headers=ph).json()
    plain = [i for i in up["images"] if i["kind"] == "image"][0]
    assert plain["layout"] is None
    assert pc.patch(f"/api/notes/{n['id']}/images/{plain['id']}/layout", json={"x": .1, "y": .1, "scale": 1, "rot": 0}, headers=ph).status_code == 404


def test_model_snapshot_becomes_a_credited_sticker_within_quota_and_rules(db):
    make_user(db, phone="01210000021", role="admin")
    make_user(db, phone="01210000022", faculty="pharmacy")
    make_user(db, phone="01210000023", faculty="dentistry")
    ac, ah = login("01210000021"); pc, ph = login("01210000022"); dc, dh = login("01210000023")
    iid = add(ac, ah).json()["id"]
    n = pc.post("/api/notes", json={"title": "t", "body": "b"}, headers=ph).json()
    url = f"/api/notes/{n['id']}/library/{iid}/snapshot"
    files = {"file": ("s.png", PNG, "image/png")}
    assert pc.post(url, files=files, headers=ph).status_code == 404            # still a draft
    ac.post(f"/api/admin/library/{iid}/publish", headers=ah)
    r = pc.post(url, files=files, headers=ph)
    st = r.json()["images"][0]
    assert r.status_code == 201 and st["kind"] == "sticker" and "BodyParts3D" in st["attribution"]
    assert pc.post(url, files={"file": ("s.png", b"not an image", "image/png")}, headers=ph).status_code == 415
    assert pc.post(url, files={"file": ("s.png", PNG + b"0" * 1_500_001, "image/png")}, headers=ph).status_code == 413
    n2 = dc.post("/api/notes", json={"title": "t", "body": "b"}, headers=dh).json()
    assert dc.post(f"/api/notes/{n2['id']}/library/{iid}/snapshot", files=files, headers=dh).status_code == 404   # another faculty
    assert pc.get(f"/api/notes/{n['id']}/images/{st['id']}").status_code == 200


def test_pack_files_are_included_in_the_installed_package():
    """The container installs the package with `pip install .`; files outside the package-data globs would be missing there and the
    migrate step (python -m app.library_pack) would fail. Found by building a wheel: it contained none of them."""
    import fnmatch, re
    from app.library_pack import ROOT
    txt = (ROOT.parents[1] / "pyproject.toml").read_text("utf-8")
    cfg = re.findall(r'"([^"]+)"', re.search(r"\[tool\.setuptools\.package-data\]\s*app = \[(.*?)\]", txt, re.S).group(1))
    files = [f.relative_to(ROOT.parent).as_posix() for f in ROOT.rglob("*") if f.is_file()]
    assert files and all(any(fnmatch.fnmatch(f, g) for g in cfg) for f in files), [f for f in files if not any(fnmatch.fnmatch(f, g) for g in cfg)]
