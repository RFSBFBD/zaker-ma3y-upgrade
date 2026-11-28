import struct, zlib
from fastapi.testclient import TestClient
from sqlalchemy import select, func

from app.lectures import storage
from app.main import app
from app.models import Note, NoteImage, User
from conftest import make_user


def png(n=1):
    def ch(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    raw = b"".join(b"\x00" + b"\xff\x00\x00" * n for _ in range(n))
    return b"\x89PNG\r\n\x1a\n" + ch(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 2, 0, 0, 0)) + ch(b"IDAT", zlib.compress(raw)) + ch(b"IEND", b"")


def login(phone):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"phone": phone, "password": "password123"})
    assert r.status_code == 200
    return c, {"x-csrf-token": r.json()["csrf"]}


def test_notebook_crud_images_and_privacy(db):
    make_user(db, phone="01200000201"); make_user(db, phone="01200000202")
    a, ha = login("01200000201"); b, hb = login("01200000202")
    n = a.post("/api/notes", json={"title": "قلب", "body": "ملاحظة"}, headers=ha).json()
    assert a.put(f"/api/notes/{n['id']}", json={"title": "قلب 2", "body": "جديد"}, headers=ha).json()["body"] == "جديد"
    card = a.post(f"/api/notes/{n['id']}/images", data={"kind": "drawing"}, files={"file": ("d.png", png(4), "image/png")}, headers=ha).json()
    img = card["images"][0]
    r = a.get(img["url"])
    assert r.status_code == 200 and r.headers["content-type"] == "image/png" and r.headers["x-content-type-options"] == "nosniff"
    # another student gets the same 404 for note, image and list
    assert b.get(img["url"]).status_code == 404 and b.put(f"/api/notes/{n['id']}", json={"body": "x"}, headers=hb).status_code == 404
    assert b.delete(f"/api/notes/{n['id']}", headers=hb).status_code == 404 and b.get("/api/notes").json() == []
    # anonymous and csrf
    assert TestClient(app).get("/api/notes").status_code in (401, 403)
    assert a.post("/api/notes", json={"body": "x"}).status_code == 403
    # delete note removes images
    assert a.delete(f"/api/notes/{n['id']}", headers=ha).status_code == 204
    db.expire_all()
    assert db.scalar(select(func.count()).select_from(NoteImage)) == 0


def test_image_validation_by_signature_and_limits(db):
    make_user(db, phone="01200000203")
    a, h = login("01200000203")
    nid = a.post("/api/notes", json={"body": ""}, headers=h).json()["id"]
    up = lambda data, name="a.png", kind="image": a.post(f"/api/notes/{nid}/images", data={"kind": kind}, files={"file": (name, data, "image/png")}, headers=h)
    assert up(b"<svg onload=alert(1)>").status_code == 415            # svg / html never accepted
    assert up(b"GIF89a....").status_code == 415
    assert up(b"RIFFxxxxWAVE").status_code == 415                      # riff but not webp
    assert up(png(2), kind="evil").status_code == 422
    assert up(b"\x89PNG\r\n\x1a\n" + b"0" * 1_600_000).status_code == 413
    for _ in range(10):
        assert up(png(2)).status_code == 201
    assert up(png(2)).status_code == 409                               # too_many_images


def test_notes_count_toward_quota_and_account_deletion_erases(db):
    u = make_user(db, phone="01200000204")
    u.quota_bytes = 3000; db.commit()
    a, h = login("01200000204")
    assert a.post("/api/notes", json={"body": "ا" * 1000}, headers=h).status_code == 201   # ~2000 bytes (UTF-8)
    assert a.post("/api/notes", json={"body": "ا" * 1000}, headers=h).status_code == 409   # quota_exceeded
    db.expire_all()
    assert storage.usage(db, u.id)["derived_bytes"] >= 2000
    nid = a.get("/api/notes").json()[0]["id"]
    a.post(f"/api/notes/{nid}/images", files={"file": ("a.png", png(2), "image/png")}, headers=h)
    assert a.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=h).status_code == 204
    from conftest import purge_now
    from sqlalchemy import select as _sel
    from app.models import User as _U
    purge_now(db, db.scalar(_sel(_U.id).where(_U.name == "طالب تجريبي", _U.deleted_at.is_not(None))))
    assert db.scalar(select(func.count()).select_from(Note)) == 0 and db.scalar(select(func.count()).select_from(NoteImage)) == 0


def test_note_cannot_link_someone_elses_lecture(db):
    make_user(db, phone="01200000205")
    a, h = login("01200000205")
    assert a.post("/api/notes", json={"body": "x", "lecture_id": 999999}, headers=h).status_code == 404
    assert a.post("/api/notes", json={"body": "x" * 20001}, headers=h).status_code == 422


def test_photo_regions_are_named_clamped_private_and_photo_only(db):
    make_user(db, phone="01200000211"); make_user(db, phone="01200000212")
    a, ha = login("01200000211"); b, hb = login("01200000212")
    n = a.post("/api/notes", json={"title": "ورقة", "body": ""}, headers=ha).json()
    card = a.post(f"/api/notes/{n['id']}/images", data={"kind": "image"}, files={"file": ("p.png", png(4), "image/png")}, headers=ha).json()
    iid = card["images"][0]["id"]; url = f"/api/notes/{n['id']}/images/{iid}/labels"
    assert card["images"][0]["labels"] == []
    r = a.put(url, json={"regions": [{"x": 0.8, "y": -1, "w": 0.9, "h": 0.1, "text": "  الأذين   الأيمن  "}]}, headers=ha)
    lab = r.json()["images"][0]["labels"][0]
    assert r.status_code == 200 and lab["text"] == "الأذين الأيمن" and lab["y"] == 0 and abs(lab["x"] + lab["w"] - 1.0) < 1e-9
    assert a.put(url, json={"regions": [{"x": 0, "y": 0, "w": .1, "h": .1, "text": "  "}]}, headers=ha).status_code == 422
    assert a.put(url, json={"regions": [{"x": 0, "y": 0, "w": .1, "h": .1, "text": "x"}] * 21}, headers=ha).status_code == 422
    assert b.put(url, json={"regions": []}, headers=hb).status_code == 404       # someone else's note
    assert a.put(url, json={"regions": []}, headers=ha).json()["images"][0]["labels"] == []  # clear
    assert a.put(url, json={"regions": []}).status_code == 403                   # csrf
    stk = a.post(f"/api/notes/{n['id']}/images", data={"kind": "drawing"}, files={"file": ("d.png", png(4), "image/png")}, headers=ha).json()["images"][-1]["id"]
    assert a.put(f"/api/notes/{n['id']}/images/{stk}/labels", json={"regions": []}, headers=ha).status_code == 200  # drawings allowed
