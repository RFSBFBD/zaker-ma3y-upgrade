from __future__ import annotations
from sqlalchemy import select

from app.models import AuditLog, User
from conftest import make_user
from test_library import add, login


def _pub(ac, h, **kw):
    i = add(ac, h, **kw).json()["id"]
    ac.post(f"/api/admin/library/{i}/publish", headers=h)
    return i


def test_my_subjects_are_private_validated_and_narrow_the_library(db):
    make_user(db, phone="01220000001", role="admin")
    make_user(db, phone="01220000002", faculty="pharmacy")
    make_user(db, phone="01220000003", faculty="pharmacy")
    make_user(db, phone="01220000004", faculty="dentistry")
    ac, ah = login("01220000001"); sc, sh = login("01220000002"); oc, oh = login("01220000003"); dc, dh = login("01220000004")
    anat = _pub(ac, ah, subjects="anatomy", title="تشريح")
    hist = _pub(ac, ah, subjects="histology", title="أنسجة")
    dent = _pub(ac, ah, faculties="dentistry", subjects="dental-anatomy", title="أسنان")
    draft = add(ac, ah, subjects="pharmacology", title="مسودة").json()["id"]            # draft: never offered
    r = sc.get("/api/my-subjects").json()
    assert r == {"chosen": [], "available": ["anatomy", "histology"]}              # nothing from another faculty or from drafts
    assert sc.put("/api/my-subjects", json={"subjects": ["histology", "Histology", " "]}, headers=sh).json()["chosen"] == ["histology"]
    assert sc.put("/api/my-subjects", json={"subjects": ["dental-anatomy"]}, headers=sh).json()["detail"] == "unknown_subject"   # other faculty
    assert sc.put("/api/my-subjects", json={"subjects": ["pharmacology"]}, headers=sh).json()["detail"] == "unknown_subject"      # draft only
    assert sc.put("/api/my-subjects", json={"subjects": ["Bad Tag!"]}, headers=sh).json()["detail"] == "bad_subjects"
    assert sc.put("/api/my-subjects", json={"subjects": ["a%d" % i for i in range(9)]}, headers=sh).status_code == 422
    assert sc.put("/api/my-subjects", json={"subjects": ["anatomy"]}).status_code in (401, 403)    # CSRF required
    assert sc.get("/api/my-subjects").json()["chosen"] == ["histology"]               # failed writes changed nothing
    assert [x["id"] for x in sc.get("/api/library?mine=1").json()] == [hist]
    assert {x["id"] for x in sc.get("/api/library").json()} == {anat, hist}            # default list is unchanged
    assert [x["id"] for x in sc.get("/api/library?mine=1&subject=anatomy").json()] == [anat]   # an explicit chip wins
    assert oc.get("/api/my-subjects").json()["chosen"] == []                           # another student is not affected
    assert {x["id"] for x in oc.get("/api/library?mine=1").json()} == {anat, hist}     # nothing chosen: mine means everything visible
    assert sc.put("/api/my-subjects", json={"subjects": []}, headers=sh).json()["chosen"] == []
    assert {x["id"] for x in sc.get("/api/library?mine=1").json()} == {anat, hist}
    assert dent not in [x["id"] for x in sc.get("/api/library").json()] and draft not in [x["id"] for x in sc.get("/api/library").json()]
    assert dc.get("/api/my-subjects").json()["available"] == ["dental-anatomy"]
    assert ac.get("/api/my-subjects").status_code == 200 and sc.get("/api/admin/library").status_code in (401, 403)


def test_changing_faculty_clears_followed_subjects(db):
    make_user(db, phone="01220000011", role="admin")
    make_user(db, phone="01220000012", faculty="pharmacy")
    ac, ah = login("01220000011"); sc, sh = login("01220000012")
    _pub(ac, ah, faculties="pharmacy,dentistry", subjects="anatomy")
    assert sc.put("/api/my-subjects", json={"subjects": ["anatomy"]}, headers=sh).json()["chosen"] == ["anatomy"]
    me = sc.get("/api/me").json()["user"]
    same = sc.patch("/api/me/profile", json={"name": "طالب", "faculty_id": "pharmacy", "level": 3, "stage": "basic"}, headers=sh)
    assert same.status_code == 200 and sc.get("/api/my-subjects").json()["chosen"] == ["anatomy"]   # same faculty keeps them
    moved = sc.patch("/api/me/profile", json={"name": "طالب", "faculty_id": "dentistry", "level": 3, "stage": "basic"}, headers=sh)
    assert moved.status_code == 200 and sc.get("/api/my-subjects").json()["chosen"] == []
