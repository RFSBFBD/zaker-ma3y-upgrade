from __future__ import annotations
import pytest

from conftest import make_user
from test_library import add, login


def obj(i, t="rect", **kw): return {"id": f"o{i}", "type": t, **kw}


def setup(db, ph_admin, ph_student, faculty="pharmacy"):
    make_user(db, phone=ph_admin, role="admin"); make_user(db, phone=ph_student, faculty=faculty)
    ac, ah = login(ph_admin); sc, sh = login(ph_student)
    model = add(ac, ah).json()["id"]; img = add(ac, ah, model=False, license="CC0-1.0", attribution="").json()["id"]
    for i in (model, img): ac.post(f"/api/admin/library/{i}/publish", headers=ah)
    nid = sc.post("/api/notes", json={"title": "n"}, headers=sh).json()["id"]
    return ac, ah, sc, sh, nid, model, img


def test_scene_saves_clamps_and_returns_in_the_note(db):
    ac, ah, sc, sh, nid, model, img = setup(db, "01240000001", "01240000002")
    objs = [obj(1, "rect", x=-5, y=0.5, w=9, h=0.0001, color="#FF0000"), obj(2, "text", text="  مرحبا  ", x=0.2, y=0.2),
            obj(3, "arrow", points=[[0.1, 0.1], [2, 0.9], [0.5, 0.5]]), obj(4, "stroke", points=[[0, 0], [0.5, 0.5], [1, 1]]),
            obj(5, "model3d", item_id=model, x=0.3, y=0.3, w=0.3, h=0.3, z="below"), obj(6, "comment", text="سؤال\n للدكتور"), obj(7, "frame", text="مقدمة"), obj(8, "ellipse")]
    r = sc.put(f"/api/notes/{nid}/scene", json={"objects": objs}, headers=sh)
    assert r.status_code == 200, r.text
    s = {o["id"]: o for o in r.json()["scene"]}
    assert s["o1"]["x"] == 0 and s["o1"]["w"] <= 1 and s["o1"]["h"] >= 0.03 and s["o1"]["color"] == "#ff0000"
    assert s["o2"]["text"] == "مرحبا" and s["o3"]["points"] == [[0.1, 0.1], [1.0, 0.9]]       # arrow keeps two clamped points
    assert s["o5"]["item_id"] == model and s["o5"]["z"] == "below" and s["o6"]["text"] == "سؤال للدكتور"
    got = [n for n in sc.get("/api/notes", headers=sh).json() if n["id"] == nid][0]
    assert len(got["scene"]) == 8


@pytest.mark.parametrize("bad", [
    [obj(1, "rect", color="red")], [obj(1, "banana")], [obj(1, "stroke", points=[[0, 0]])], [obj(1, "stroke", points=[[0, 0, 0], [1, 1]])],
    [obj(1), obj(1)], [{"id": "bad id!", "type": "rect"}], [obj(1, "model3d")], [obj(1, "model3d", item_id=999999)],
    [obj(i, "model3d", item_id=1) for i in range(7)], [obj(i) for i in range(121)], [obj(1, "stroke", points=[[0.1, 0.1]] * 151)]])
def test_invalid_scenes_are_refused_and_change_nothing(db, bad):
    ac, ah, sc, sh, nid, model, img = setup(db, "01240000003", "01240000004")
    if bad and bad[0].get("item_id") == 1:
        bad = [{**o, "item_id": model} for o in bad]
    assert sc.put(f"/api/notes/{nid}/scene", json={"objects": bad}, headers=sh).status_code in (404, 422)
    assert [n for n in sc.get("/api/notes", headers=sh).json() if n["id"] == nid][0]["scene"] == []


def test_3d_object_needs_a_visible_model_and_notes_are_private(db):
    ac, ah, sc, sh, nid, model, img = setup(db, "01240000005", "01240000006")
    make_user(db, phone="01240000007", faculty="dentistry"); dc, dh = login("01240000007")
    assert sc.put(f"/api/notes/{nid}/scene", json={"objects": [obj(1, "model3d", item_id=img)]}, headers=sh).status_code == 422      # an image is not a model
    draft = add(ac, ah).json()["id"]                                                                                                  # unpublished
    assert sc.put(f"/api/notes/{nid}/scene", json={"objects": [obj(1, "model3d", item_id=draft)]}, headers=sh).status_code == 404
    other = dc.post("/api/notes", json={"title": "x"}, headers=dh).json()["id"]
    assert dc.put(f"/api/notes/{nid}/scene", json={"objects": []}, headers=dh).status_code == 404                                    # not their note
    assert dc.put(f"/api/notes/{other}/scene", json={"objects": [obj(1, "model3d", item_id=model)]}, headers=dh).status_code == 404  # another faculty's model


def test_image_object_must_be_a_sticker_of_this_note(db):
    ac, ah, sc, sh, nid, model, img = setup(db, "01240000008", "01240000009")
    st = sc.post(f"/api/notes/{nid}/library/{img}", headers=sh).json()["images"][0]["id"]
    other = sc.post("/api/notes", json={"title": "o"}, headers=sh).json()["id"]
    assert sc.put(f"/api/notes/{nid}/scene", json={"objects": [obj(1, "image", image_id=st)]}, headers=sh).status_code == 200
    assert sc.put(f"/api/notes/{other}/scene", json={"objects": [obj(1, "image", image_id=st)]}, headers=sh).status_code == 422
    assert sc.put(f"/api/notes/{nid}/scene", json={"objects": [obj(1, "image")]}, headers=sh).status_code == 422


def test_comment_threads_keep_replies_resolved_flag_and_drop_junk(db):
    ac, ah, sc, sh, nid, model, img = setup(db, "01240000011", "01240000012")
    rep = [{"id": "r1", "text": "  رد   أول  ", "at": "2026-11-28T10:00:00+00:00"}, {"id": "r2", "text": "   "}, {"id": "r1", "text": "مكرر"}, {"id": "r3", "text": "x" * 300}]
    objs = [obj(1, "comment", text="سؤال", replies=rep, resolved=True), obj(2, "text", text="hi", replies=rep, resolved=True)]
    r = sc.put(f"/api/notes/{nid}/scene", json={"objects": objs}, headers=sh)
    assert r.status_code == 200, r.text
    s = {o["id"]: o for o in r.json()["scene"]}
    assert [x["id"] for x in s["o1"]["replies"]] == ["r1", "r3"] and s["o1"]["replies"][0]["text"] == "رد أول"
    assert s["o1"]["replies"][1]["at"] and s["o1"]["resolved"] is True
    assert "replies" not in s["o2"] and "resolved" not in s["o2"]            # only comments carry threads
    assert sc.get("/api/notes", headers=sh).json()[0]["scene"][0]["replies"][0]["id"] == "r1"
    too_many = [{"id": f"r{i}", "text": "a"} for i in range(21)]
    assert sc.put(f"/api/notes/{nid}/scene", json={"objects": [obj(1, "comment", replies=too_many)]}, headers=sh).status_code == 422
    long = [{"id": "r1", "text": "a" * 301}]
    assert sc.put(f"/api/notes/{nid}/scene", json={"objects": [obj(1, "comment", replies=long)]}, headers=sh).status_code == 422
