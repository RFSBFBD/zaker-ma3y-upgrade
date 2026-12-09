from fastapi.testclient import TestClient

from app.main import app
from app.models import NoteImage
from conftest import make_user
from test_notes import login, png


def test_student_makes_a_sticker_lists_it_and_reuses_it_in_another_note(db):
    make_user(db, phone="01500000401"); make_user(db, phone="01500000402")
    a, ha = login("01500000401"); b, hb = login("01500000402")
    n1 = a.post("/api/notes", json={"title": "قلب", "body": "x"}, headers=ha).json()
    n2 = a.post("/api/notes", json={"title": "تنفس", "body": "y"}, headers=ha).json()
    card = a.post(f"/api/notes/{n1['id']}/images", data={"kind": "sticker"}, files={"file": ("s.png", png(3), "image/png")}, headers=ha).json()
    st = card["images"][0]
    assert st["kind"] == "sticker" and st["attribution"] is None
    mine = a.get("/api/my-stickers").json()
    assert len(mine) == 1 and mine[0]["id"] == st["id"] and mine[0]["url"] == st["url"]
    # the same sticker goes into the other note as a real copy
    got = a.post(f"/api/notes/{n2['id']}/stickers/{st['id']}", headers=ha).json()
    copy = [i for i in got["images"] if i["kind"] == "sticker"]
    assert len(copy) == 1 and copy[0]["id"] != st["id"]
    assert a.get(copy[0]["url"]).content == a.get(st["url"]).content
    mine2 = a.get("/api/my-stickers").json()
    assert len(mine2) == 1 and mine2[0]["id"] == copy[0]["id"]   # the same picture is listed once, as its newest copy
    a.post(f"/api/notes/{n2['id']}/images", data={"kind": "sticker"}, files={"file": ("s2.png", png(5), "image/png")}, headers=ha)
    assert len(a.get("/api/my-stickers").json()) == 2            # a different picture is a sticker of its own
    # another student can neither see nor reuse it
    assert b.get("/api/my-stickers").json() == []
    assert b.post(f"/api/notes/{n2['id']}/stickers/{st['id']}", headers=hb).status_code == 404
    assert b.get(st["url"]).status_code == 404


def test_a_picture_or_drawing_becomes_a_sticker_and_a_library_sticker_keeps_its_credit(db):
    u = make_user(db, phone="01500000403")
    a, ha = login("01500000403")
    n = a.post("/api/notes", json={"title": "t", "body": "b"}, headers=ha).json()
    card = a.post(f"/api/notes/{n['id']}/images", data={"kind": "image"}, files={"file": ("p.png", png(2), "image/png")}, headers=ha).json()
    img = card["images"][0]
    assert a.get("/api/my-stickers").json() == []
    card = a.patch(f"/api/notes/{n['id']}/images/{img['id']}/kind", json={"kind": "sticker"}, headers=ha).json()
    assert card["images"][0]["kind"] == "sticker" and len(a.get("/api/my-stickers").json()) == 1
    assert a.patch(f"/api/notes/{n['id']}/images/{img['id']}/kind", json={"kind": "video"}, headers=ha).status_code == 422
    # a library sticker carries a credit line: it is not the student's own sticker and cannot be turned into a plain picture
    lib = NoteImage(note_id=n["id"], user_id=u.id, kind="sticker", mime="image/png", size_bytes=1, data=png(1), attribution="BodyParts3D, CC BY-SA")
    db.add(lib); db.commit()
    assert a.patch(f"/api/notes/{n['id']}/images/{lib.id}/kind", json={"kind": "image"}, headers=ha).status_code == 422
    assert all(s["id"] != lib.id for s in a.get("/api/my-stickers").json())


def test_bad_upload_kind_is_refused(db):
    make_user(db, phone="01500000404")
    a, ha = login("01500000404")
    n = a.post("/api/notes", json={"title": "t", "body": "b"}, headers=ha).json()
    r = a.post(f"/api/notes/{n['id']}/images", data={"kind": "video"}, files={"file": ("p.png", png(1), "image/png")}, headers=ha)
    assert r.status_code == 422 and r.json()["detail"] == "bad_kind"


def test_canvas_keeps_marker_thickness_and_opacity(db):
    make_user(db, phone="01500000405")
    a, ha = login("01500000405")
    n = a.post("/api/notes", json={"title": "t", "body": "b"}, headers=ha).json()
    body = {"objects": [
        {"id": "m1", "type": "marker", "x": 0.1, "y": 0.1, "w": 0.2, "h": 0.05, "color": "#f0a61f", "width": 18, "alpha": 0.35,
         "points": [[0.1, 0.1], [0.3, 0.12]]},
        {"id": "p1", "type": "stroke", "x": 0.1, "y": 0.2, "w": 0.2, "h": 0.1, "color": "#10202f", "width": 4,
         "points": [[0.1, 0.2], [0.2, 0.25]]},
        {"id": "o1", "type": "stroke", "x": 0.1, "y": 0.3, "w": 0.2, "h": 0.1, "color": "#10202f", "points": [[0.1, 0.3], [0.2, 0.35]]},
        {"id": "m2", "type": "marker", "x": 0.4, "y": 0.4, "w": 0.2, "h": 0.05, "color": "#0e7c73", "width": 99, "alpha": 0,
         "points": [[0.4, 0.4], [0.5, 0.45]]},
    ]}
    r = a.put(f"/api/notes/{n['id']}/scene", json=body, headers=ha)
    assert r.status_code == 200, r.text
    objs = {o["id"]: o for o in r.json()["scene"]}
    assert objs["m1"]["type"] == "marker" and objs["m1"]["width"] == 18 and objs["m1"]["alpha"] == 0.35
    assert objs["p1"]["alpha"] == 1 and objs["p1"]["width"] == 4
    assert objs["o1"]["width"] == 2.5 and objs["o1"]["alpha"] == 1      # an older note without the new fields still loads
    assert objs["m2"]["width"] == 24 and objs["m2"]["alpha"] == 0.05    # clamped
