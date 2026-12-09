"""Notebook engine: the versioned document, its persistence rules and its access checks.

These are the tests the directive asks for before any notebook UI exists: ownership, validation,
version conflicts, idempotency, asset visibility, history and restore. They run against a real
PostgreSQL (see conftest), not a stand-in.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.lectures import storage
from app.main import app
from app.models import Notebook, NotebookVersion
from app.notebook import schema as nbs
from conftest import make_user
from test_library import PNG, add, login


def doc(text: str = "قلب", **over) -> dict:
    """A minimal valid document: one text element."""
    d = {"schema": "nibras.notebook/v1", "schema_version": 1, "mode": "canvas",
         "elements": [{"id": "e1", "type": "text", "geometry": {"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.1},
                       "content": {"text": text}}]}
    d.update(over)
    return d


def create(c, h, **body):
    return c.post("/api/notebooks", json={"title": "نوت", **body}, headers=h)


def save(c, h, nid, base, document, rid="req-00000001"):
    return c.put(f"/api/notebooks/{nid}", json={"base_version": base, "request_id": rid, "document": document}, headers=h)


def test_create_read_save_bumps_version_and_keeps_history(db):
    make_user(db, phone="01250000001")
    c, h = login("01250000001")
    r = create(c, h, document=doc("القلب"))
    assert r.status_code == 201, r.text
    nb = r.json()
    assert nb["version"] == 1 and nb["element_count"] == 1 and nb["document"]["elements"][0]["content"]["text"] == "القلب"
    assert nb["document"]["schema"] == "nibras.notebook/v1"

    r2 = save(c, h, nb["id"], 1, doc("القلب والأوعية"))
    assert r2.status_code == 200, r2.text
    assert r2.json()["version"] == 2
    got = c.get(f"/api/notebooks/{nb['id']}", headers=h).json()
    assert got["version"] == 2 and got["document"]["elements"][0]["content"]["text"] == "القلب والأوعية"
    # history keeps both revisions, newest first
    vs = c.get(f"/api/notebooks/{nb['id']}/versions", headers=h).json()["items"]
    assert [v["version"] for v in vs] == [2, 1]
    assert c.get(f"/api/notebooks/{nb['id']}/versions/1", headers=h).json()["document"]["elements"][0]["content"]["text"] == "القلب"
    # an unchanged document is not a new version
    r3 = save(c, h, nb["id"], 2, doc("القلب والأوعية"), rid="req-00000002")
    assert r3.status_code == 200 and r3.json()["version"] == 2


def test_stale_save_is_refused_with_the_server_document(db):
    make_user(db, phone="01250000002")
    c, h = login("01250000002")
    nid = create(c, h, document=doc("أ")).json()["id"]
    assert save(c, h, nid, 1, doc("ب"), rid="req-0000000a").json()["version"] == 2
    # a second editor still believes it is on version 1: it must not overwrite version 2
    stale = save(c, h, nid, 1, doc("ج"), rid="req-0000000b")
    assert stale.status_code == 409
    detail = stale.json()["detail"]
    assert detail["code"] == "version_conflict" and detail["current_version"] == 2
    assert detail["document"]["elements"][0]["content"]["text"] == "ب"      # the server's own copy comes back
    assert c.get(f"/api/notebooks/{nid}", headers=h).json()["document"]["elements"][0]["content"]["text"] == "ب"


def test_replayed_request_id_does_not_create_a_second_version(db):
    make_user(db, phone="01250000003")
    c, h = login("01250000003")
    nid = create(c, h, document=doc("أ")).json()["id"]
    first = save(c, h, nid, 1, doc("ب"), rid="req-replay-01")
    again = save(c, h, nid, 1, doc("ب"), rid="req-replay-01")     # a retry after a dropped response
    assert first.status_code == again.status_code == 200
    assert first.json()["version"] == again.json()["version"] == 2
    assert db.query(NotebookVersion).filter(NotebookVersion.notebook_id == nid).count() == 2   # v1 + v2 only


def test_other_student_gets_404_and_anonymous_is_refused(db):
    make_user(db, phone="01250000004"); make_user(db, phone="01250000005")
    a, ha = login("01250000004"); b, hb = login("01250000005")
    nid = create(a, ha, document=doc()).json()["id"]
    assert b.get(f"/api/notebooks/{nid}", headers=hb).status_code == 404
    assert save(b, hb, nid, 1, doc("x"), rid="req-0000000c").status_code == 404
    assert b.delete(f"/api/notebooks/{nid}", headers=hb).status_code == 404
    assert b.get("/api/notebooks", headers=hb).json()["items"] == []
    assert TestClient(app).get("/api/notebooks").status_code in (401, 403)
    assert a.post("/api/notebooks", json={"title": "x"}).status_code == 403            # csrf
    assert b.get(f"/api/notebooks/{nid}/versions", headers=hb).status_code == 404


@pytest.mark.parametrize("bad,code", [
    ({"schema": "other/v1", "elements": []}, "invalid_document"),
    ({"elements": [{"id": "e1", "type": "banana", "geometry": {"x": .1, "y": .1, "w": .1, "h": .1}}]}, "invalid_document"),
    ({"elements": [{"id": "e1", "type": "text", "geometry": {"x": .1, "y": .1, "w": .1, "h": .1}, "content": {"text": ""}}]}, "invalid_document"),
    ({"elements": [{"id": "e1", "type": "text", "geometry": {"x": .9, "y": .1, "w": .5, "h": .1}, "content": {"text": "x"}}]}, "invalid_document"),
    ({"elements": [{"id": "e1", "type": "text", "geometry": {"x": .1, "y": .1, "w": .1, "h": .1}, "content": {"text": "x"}},
                   {"id": "e1", "type": "text", "geometry": {"x": .2, "y": .2, "w": .1, "h": .1}, "content": {"text": "y"}}]}, "invalid_document"),
    ({"elements": [{"id": "e1", "type": "image", "geometry": {"x": .1, "y": .1, "w": .1, "h": .1}}]}, "invalid_document"),
    ({"elements": [{"id": "e1", "type": "model3d", "geometry": {"x": .1, "y": .1, "w": .1, "h": .1},
                    "content": {"asset_id": 1}}]}, "invalid_document"),          # no asset_version
    ({"elements": [{"id": "e1", "type": "text", "geometry": {"x": .1, "y": .1, "w": .1, "h": .1},
                    "content": {"text": "data:image/png;base64,AAAA"}}]}, "inline_binary_not_allowed"),
    ({"elements": [{"id": "e1", "type": "text", "geometry": {"x": .1, "y": .1, "w": .1, "h": .1},
                    "content": {"text": "A" * 3000}}]}, "inline_binary_not_allowed"),
])
def test_invalid_documents_are_refused(db, bad, code):
    make_user(db, phone="01250000006")
    c, h = login("01250000006")
    d = {"schema": "nibras.notebook/v1", "schema_version": 1, "mode": "canvas", "elements": [], **bad}
    r = create(c, h, document=d)
    assert r.status_code == 422, r.text
    assert r.json()["detail"]["code"] == code
    assert db.query(Notebook).count() == 0


def test_document_size_and_element_count_are_capped(db):
    make_user(db, phone="01250000007")
    c, h = login("01250000007")
    many = [{"id": f"e{i}", "type": "text", "geometry": {"x": 0.0, "y": 0.0, "w": 0.1, "h": 0.1}, "content": {"text": "x"}}
            for i in range(nbs.MAX_ELEMENTS + 1)]
    r = create(c, h, document={"schema": "nibras.notebook/v1", "schema_version": 1, "elements": many})
    assert r.status_code == 422 and r.json()["detail"]["code"] == "invalid_document"
    huge = create(c, h, document=doc("ا" * 400_000))
    assert huge.status_code in (413, 422)                     # one text element over MAX_TEXT, or the doc over its cap


def test_library_asset_must_be_published_and_of_my_faculty(db):
    make_user(db, phone="01250000008", role="admin", faculty="pharmacy")
    make_user(db, phone="01250000009", faculty="pharmacy")
    make_user(db, phone="01250000010", faculty="dentistry")
    ac, ah = login("01250000008"); pc, ph = login("01250000009"); dc, dh = login("01250000010")
    model = add(ac, ah).json()["id"]                              # draft: nobody may reference it yet
    body = {"elements": [{"id": "m1", "type": "model3d", "geometry": {"x": .1, "y": .1, "w": .3, "h": .4},
                          "content": {"asset_id": model, "asset_version": 1}}],
            "schema": "nibras.notebook/v1", "schema_version": 1}
    assert create(pc, ph, document=body).json()["detail"]["code"] == "asset_not_visible"
    assert ac.post(f"/api/admin/library/{model}/publish", headers=ah).status_code == 200
    ok = create(pc, ph, document=body)
    assert ok.status_code == 201, ok.text
    assert create(dc, dh, document=body).json()["detail"]["code"] == "asset_not_visible"     # another faculty
    # a version the server cannot verify is refused rather than stored
    v2 = {"elements": [{"id": "m1", "type": "model3d", "geometry": {"x": .1, "y": .1, "w": .3, "h": .4},
                        "content": {"asset_id": model, "asset_version": 2}}],
          "schema": "nibras.notebook/v1", "schema_version": 1}
    assert create(pc, ph, document=v2).json()["detail"]["code"] == "asset_version_unknown"


def test_note_image_refs_must_be_the_students_own(db):
    make_user(db, phone="01250000011"); make_user(db, phone="01250000012")
    a, ha = login("01250000011"); b, hb = login("01250000012")
    body = {"elements": [{"id": "i1", "type": "sticker", "geometry": {"x": .1, "y": .1, "w": .2, "h": .2},
                          "refs": [{"kind": "note_image", "id": 987654}]}],
            "schema": "nibras.notebook/v1", "schema_version": 1}
    assert create(a, ha, document=body).json()["detail"]["code"] == "image_not_owned"
    assert create(b, hb, document=body).json()["detail"]["code"] == "image_not_owned"


def test_restore_writes_a_new_version_and_never_rewrites_history(db):
    make_user(db, phone="01250000013")
    c, h = login("01250000013")
    nid = create(c, h, document=doc("الأول")).json()["id"]
    save(c, h, nid, 1, doc("التاني"), rid="req-restore-01")
    r = c.post(f"/api/notebooks/{nid}/restore", json={"version": 1, "base_version": 2, "request_id": "req-restore-02"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 3 and r.json()["document"]["elements"][0]["content"]["text"] == "الأول"
    vs = [v["version"] for v in c.get(f"/api/notebooks/{nid}/versions", headers=h).json()["items"]]
    assert vs == [3, 2, 1]                                     # nothing removed
    assert c.get(f"/api/notebooks/{nid}/versions/2", headers=h).json()["document"]["elements"][0]["content"]["text"] == "التاني"
    assert c.post(f"/api/notebooks/{nid}/restore", json={"version": 99, "base_version": 3, "request_id": "req-restore-03"}, headers=h).status_code == 404


def test_delete_is_soft_and_stops_counting_toward_quota(db):
    u = make_user(db, phone="01250000014")
    u.quota_bytes = 2_000_000
    db.commit()
    c, h = login("01250000014")
    nid = create(c, h, document=doc("نص" * 500)).json()["id"]
    db.expire_all()
    used = storage.usage(db, u.id)["derived_bytes"]
    assert used >= 1000
    assert c.delete(f"/api/notebooks/{nid}", headers=h).status_code == 204
    db.expire_all()
    assert storage.usage(db, u.id)["derived_bytes"] < used
    assert c.get(f"/api/notebooks/{nid}", headers=h).status_code == 404
    assert c.get("/api/notebooks", headers=h).json()["items"] == []
    assert db.query(NotebookVersion).filter(NotebookVersion.notebook_id == nid).count() >= 1   # history kept for recovery


def test_quota_is_enforced_on_create(db):
    u = make_user(db, phone="01250000015")
    u.quota_bytes = 500
    db.commit()
    c, h = login("01250000015")
    r = create(c, h, document=doc("ا" * 1000))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "quota_exceeded"


def test_list_never_ships_the_documents_and_pages(db):
    make_user(db, phone="01250000016")
    c, h = login("01250000016")
    for i in range(3):
        assert create(c, h, document=doc(f"ن{i}")).status_code == 201
    first = c.get("/api/notebooks?limit=2", headers=h).json()
    assert len(first["items"]) == 2 and "document" not in first["items"][0]
    assert first["next_cursor"]
    second = c.get(f"/api/notebooks?limit=2&cursor={first['next_cursor']}", headers=h).json()
    assert len(second["items"]) == 1 and second["next_cursor"] is None
    assert c.get("/api/notebooks?cursor=garbage", headers=h).json()["detail"]["code"] == "bad_cursor"


def test_locked_account_keeps_writing_while_the_switch_is_off(db):
    """Decision 1 (audit §12) is a switch, not a redesign: default off = today's behaviour."""
    from app.api import notebooks as nbapi
    assert nbapi.WRITE_REQUIRES_ACCESS is False
    make_user(db, phone="01250000031")
    c, h = login("01250000031")
    nb = create(c, h, document=doc()).json()
    db.execute(text("UPDATE users SET status = 'locked' WHERE phone = '01250000031'"))
    db.commit()
    assert save(c, h, nb["id"], 1, doc("مقفول"), rid="req-00000031").status_code == 200


def test_switch_on_refuses_writes_from_a_locked_account_and_keeps_reads(db, monkeypatch):
    from app.api import notebooks as nbapi
    monkeypatch.setattr(nbapi, "WRITE_REQUIRES_ACCESS", True)
    make_user(db, phone="01250000032")
    c, h = login("01250000032")
    nb = create(c, h, document=doc("قبل القفل")).json()
    db.execute(text("UPDATE users SET status = 'locked' WHERE phone = '01250000032'"))
    db.commit()

    r = save(c, h, nb["id"], 1, doc("بعد القفل"), rid="req-00000032")
    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "account_locked"
    assert create(c, h, document=doc()).status_code == 403
    # reading is untouched: the student still sees everything already saved
    got = c.get(f"/api/notebooks/{nb['id']}", headers=h)
    assert got.status_code == 200 and got.json()["document"]["elements"][0]["content"]["text"] == "قبل القفل"
    # an unlocked account writes normally with the switch on
    db.execute(text("UPDATE users SET status = 'active', active_until = now() + interval '30 days' WHERE phone = '01250000032'"))
    db.commit()
    assert save(c, h, nb["id"], 1, doc("مفتوح"), rid="req-00000033").status_code == 200


def test_text_marks_and_direction_round_trip_and_stay_bounded(db):
    """B2 text: bold/italic/underline/strike, line height and a forced base direction survive the round trip,
    and the bounds still refuse nonsense."""
    make_user(db, phone="01250000041")
    c, h = login("01250000041")
    d = doc("نص")
    d["elements"][0]["style"] = {"font_weight": 700, "font_style": "italic", "underline": True, "strike": False,
                                 "line_height": 1.4, "dir": "rtl", "align": "center", "font_size": 20}
    r = create(c, h, document=d)
    assert r.status_code == 201, r.text
    style = c.get(f"/api/notebooks/{r.json()['id']}", headers=h).json()["document"]["elements"][0]["style"]
    assert style["font_style"] == "italic" and style["underline"] is True and style["dir"] == "rtl"

    too_tall = doc("نص")
    too_tall["elements"][0]["style"] = {"line_height": 9}
    assert create(c, h, document=too_tall).status_code == 422
    bad_style = doc("نص")
    bad_style["elements"][0]["style"] = {"font_style": "oblique"}
    assert create(c, h, document=bad_style).status_code == 422


# ---------------------------------------------------------------- pages (schema version 2)

def el(eid: str, text: str = "قلب") -> dict:
    return {"id": eid, "type": "text", "geometry": {"x": 0.1, "y": 0.1, "w": 0.3, "h": 0.1},
            "content": {"text": text}}


def paged(pages: list[dict], **over) -> dict:
    d = {"schema": "nibras.notebook/v1", "schema_version": 2, "mode": "page",
         "page": {"size": "a4", "width_pt": 595, "height_pt": 842, "background": "ruled", "margin_pt": 36},
         "pages": pages}
    d.update(over)
    return d


def test_version_two_reads_every_page():
    """A version 2 document keeps each page's elements in its own block, and everything that walks a document
    (refs, stats, asset pins) walks all of them."""
    d = nbs.validate_document(paged([
        {"id": "p1", "elements": [el("e1"), el("e2")]},
        {"id": "p2", "elements": [el("e3")]},
    ]))
    assert [e.id for e in d.iter_elements()] == ["e1", "e2", "e3"]
    _bytes, elements = nbs.document_stats(d)
    assert elements == 3


def refused(document: dict, needle: str) -> None:
    with pytest.raises(nbs.SchemaError) as e:
        nbs.validate_document(document)
    assert needle in f"{e.value.code} {e.value.message}", e.value.message


def test_version_two_refuses_top_level_elements():
    refused(paged([{"id": "p1", "elements": []}], elements=[el("e1")]), "elements_belong_to_pages")


def test_the_same_element_id_on_two_pages_is_refused():
    refused(paged([{"id": "p1", "elements": [el("e1")]},
                   {"id": "p2", "elements": [el("e1")]}]), "duplicate_element_id")


def test_the_board_stays_one_page():
    refused(paged([{"id": "p1", "elements": []}, {"id": "p2", "elements": []}], mode="canvas", page=None),
            "canvas_has_one_page")


def test_version_one_documents_are_still_valid_and_are_one_page():
    d = nbs.validate_document(doc())
    assert [e.id for e in d.iter_elements()] == ["e1"]
    assert d.pages == [] and d.schema_version == 1


def test_pages_without_version_two_are_refused():
    refused(doc(pages=[{"id": "p1", "elements": []}]), "pages_need_schema_version_2")


def test_pages_round_trip_through_the_api_and_keep_their_own_elements(db):
    make_user(db, phone="01250000051")
    c, h = login("01250000051")
    d = paged([{"id": "p1", "elements": [el("e1", "صفحة أولى")]},
               {"id": "p2", "elements": [el("e2", "صفحة تانية")]}])
    r = create(c, h, document=d)
    assert r.status_code == 201, r.text
    got = c.get(f"/api/notebooks/{r.json()['id']}", headers=h).json()
    assert got["schema_version"] == 2
    pages = got["document"]["pages"]
    assert [p["id"] for p in pages] == ["p1", "p2"]
    assert [p["elements"][0]["content"]["text"] for p in pages] == ["صفحة أولى", "صفحة تانية"]
    assert got["document"]["elements"] == []


# ---------------------------------------------------------------- annotations

def test_canvas_annotation_round_trips(db):
    """A note pinned to a region of the page is a document element, not a side table: it saves and reloads with
    the page it belongs to."""
    make_user(db, phone="01250000081")
    c, h = login("01250000081")
    d = doc()
    d["elements"].append({"id": "e9", "type": "annotation",
                          "geometry": {"x": 0.4, "y": 0.4, "w": 0.2, "h": 0.08},
                          "content": {"text": "هنا بيبدأ الشريان الأورطي"}})
    r = create(c, h, document=d)
    assert r.status_code == 201, r.text
    got = c.get(f"/api/notebooks/{r.json()['id']}", headers=h).json()["document"]["elements"]
    note = [e for e in got if e["type"] == "annotation"][0]
    assert note["content"]["text"] == "هنا بيبدأ الشريان الأورطي"
    assert note["geometry"]["x"] == 0.4


def test_structure_annotations_keep_their_key_and_their_mesh(db):
    """A note on a structure stores the atlas key and the mesh it was made on, so it can be reattached when the
    model is replaced and still reads on a model the atlas does not cover."""
    make_user(db, phone="01250000082")
    c, h = login("01250000082")
    up = c.post("/api/assets", files={"file": ("p.png", PNG, "image/png")}, headers=h).json()
    d = doc()
    d["elements"] = [{
        "id": "e1", "type": "model3d", "geometry": {"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.3},
        "content": {"asset_id": up["id"], "asset_version": up["version"], "structure": "atrium", "structure_id": "heart.atrium",
                    "annotations": [
                        {"id": "n1", "text": "الأذين الأيمن", "structure_id": "heart.atrium", "mesh": "atrium"},
                        {"id": "n2", "text": "لسه مش في الأطلس", "mesh": "trabeculae"},
                    ]},
        "refs": [{"kind": "upload", "id": up["id"], "version": up["version"]}],
    }]
    r = create(c, h, document=d)
    assert r.status_code == 201, r.text
    got = c.get(f"/api/notebooks/{r.json()['id']}", headers=h).json()["document"]["elements"][0]
    notes = got["content"]["annotations"]
    assert [n["id"] for n in notes] == ["n1", "n2"]
    assert notes[0]["structure_id"] == "heart.atrium" and notes[0]["mesh"] == "atrium"
    assert notes[1].get("structure_id") is None and notes[1]["mesh"] == "trabeculae"   # absent, not null: the stored form drops empty fields


def test_an_annotation_needs_text_and_a_valid_key(db):
    make_user(db, phone="01250000083")
    c, h = login("01250000083")
    empty = doc()
    empty["elements"].append({"id": "e9", "type": "annotation", "geometry": {"x": 0.4, "y": 0.4, "w": 0.2, "h": 0.08},
                              "content": {"text": "  "}})
    assert create(c, h, document=empty).status_code == 422

    up = c.post("/api/assets", files={"file": ("p.png", PNG, "image/png")}, headers=h).json()
    bad = doc()
    bad["elements"] = [{"id": "e1", "type": "model3d", "geometry": {"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.3},
                        "content": {"asset_id": up["id"], "asset_version": up["version"],
                                    "annotations": [{"id": "n1", "text": "x", "structure_id": "Heart Atrium"}]}}]
    assert create(c, h, document=bad).status_code == 422


def test_a_note_can_point_at_a_spot_on_the_model(db):
    """The point is in the model's own space, so it is camera-independent and survives a reload unchanged."""
    make_user(db, phone="01250000091")
    c, h = login("01250000091")
    up = c.post("/api/assets", files={"file": ("p.png", PNG, "image/png")}, headers=h).json()
    d = doc()
    d["elements"] = [{
        "id": "e1", "type": "model3d", "geometry": {"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.3},
        "content": {"asset_id": up["id"], "asset_version": up["version"], "structure": "atrium", "structure_id": "heart.atrium",
                    "annotations": [{"id": "n1", "text": "هنا الصمام", "structure_id": "heart.atrium",
                                     "mesh": "atrium", "point": [0.25, -0.5, 1.75]}]},
        "refs": [{"kind": "upload", "id": up["id"], "version": up["version"]}],
    }]
    r = create(c, h, document=d)
    assert r.status_code == 201, r.text
    note = c.get(f"/api/notebooks/{r.json()['id']}", headers=h).json()["document"]["elements"][0]["content"]["annotations"][0]
    assert note["point"] == [0.25, -0.5, 1.75]
    assert note["structure_id"] == "heart.atrium" and note["mesh"] == "atrium"


def test_a_point_must_have_three_numbers(db):
    make_user(db, phone="01250000092")
    c, h = login("01250000092")
    up = c.post("/api/assets", files={"file": ("p.png", PNG, "image/png")}, headers=h).json()
    d = doc()
    d["elements"] = [{
        "id": "e1", "type": "model3d", "geometry": {"x": 0.2, "y": 0.2, "w": 0.3, "h": 0.3},
        "content": {"asset_id": up["id"], "asset_version": up["version"],
                    "annotations": [{"id": "n1", "text": "x", "point": [1, 2]}]},
        "refs": [{"kind": "upload", "id": up["id"], "version": up["version"]}],
    }]
    assert create(c, h, document=d).status_code == 422

def test_the_old_notes_surface_is_off_until_the_switch_says_otherwise(db, monkeypatch):
    """The notebook replaces the old notes workspace: one switch, off by default, and the old page comes back with it."""
    from app.api import notebooks as nbapi
    make_user(db, phone="01270000001", role="student")
    c, h = login("01270000001")
    assert c.get("/api/features", headers=h).json() == {"old_notes": False, "notebook_pdf": "raster"}
    monkeypatch.setattr(nbapi, "OLD_NOTES_UI", True)
    assert c.get("/api/features", headers=h).json()["old_notes"] is True


def test_a_notebook_belongs_to_a_lecture_and_is_found_from_it(db):
    """`lecture_id` existed in the schema with nothing setting it: the notebook could not be found from its lecture."""
    from app.models import Lecture, Subject

    u = make_user(db, phone="01250000061")
    c, h = login("01250000061")
    sub = Subject(user_id=u.id, name="تشريح")
    db.add(sub)
    db.commit()
    lec = Lecture(user_id=u.id, subject_id=sub.id, title="القلب", source="text")
    db.add(lec)
    db.commit()

    nid = create(c, h, document=doc()).json()["id"]
    r = c.post(f"/api/notebooks/{nid}/lecture", json={"lecture_id": lec.id}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["lecture_id"] == lec.id

    listed = c.get(f"/api/notebooks?lecture_id={lec.id}", headers=h).json()["items"]
    assert [i["id"] for i in listed] == [nid]
    create(c, h, document=doc("تاني"))  # a notebook with no lecture stays out of that filter
    assert [i["id"] for i in c.get(f"/api/notebooks?lecture_id={lec.id}", headers=h).json()["items"]] == [nid]
    assert len(c.get("/api/notebooks", headers=h).json()["items"]) == 2

    off = c.post(f"/api/notebooks/{nid}/lecture", json={"lecture_id": None}, headers=h)
    assert off.status_code == 200 and off.json()["lecture_id"] is None


def test_attaching_someone_elses_lecture_is_not_found(db):
    from app.models import Lecture, Subject

    owner = make_user(db, phone="01250000062")
    make_user(db, phone="01250000063")
    sub = Subject(user_id=owner.id, name="تشريح")
    db.add(sub)
    db.commit()
    lec = Lecture(user_id=owner.id, subject_id=sub.id, title="خاص", source="text")
    db.add(lec)
    db.commit()

    c, h = login("01250000063")
    nid = create(c, h, document=doc()).json()["id"]
    r = c.post(f"/api/notebooks/{nid}/lecture", json={"lecture_id": lec.id}, headers=h)
    assert r.status_code == 404
    assert r.json()["detail"]["code"] == "lecture_not_found"
