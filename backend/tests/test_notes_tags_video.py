from __future__ import annotations
import pytest
from sqlalchemy import select

from app.models import Lecture, Note
from test_quiz import ready_lecture
from conftest import make_user
from test_library import login

TS = "0:00 مقدمة عن الكلية.\n\n1:05 الكلية بتفلتر الدم وبتطلع البول بكميات منتظمة.\n\n1:02:30 الخلاصة والمراجعة النهائية للمحاضرة كلها."


def test_notes_tags_search_filters_review_file_and_privacy(db):
    u = make_user(db, phone="01220000503"); make_user(db, phone="01220000504"); lec = ready_lecture(db, u)
    c, h = login("01220000503"); o, oh = login("01220000504")
    a = c.post("/api/notes", json={"title": "الكلية", "body": "بتفلتر الدم", "tags": ["#كلى", " كلى ", "امتحان"], "lecture_id": lec.id}, headers=h).json()
    assert a["tags"] == ["كلى", "امتحان"]                                                       # cleaned, de-duplicated
    b = c.post("/api/notes", json={"title": "القلب", "body": "أربع حجرات", "tags": ["قلب"]}, headers=h).json()
    ids = lambda **q: [n["id"] for n in c.get("/api/notes", params=q, headers=h).json()]
    assert set(ids()) == {a["id"], b["id"]} and ids(q="فلتر") == [a["id"]] and ids(q="قلب") == [b["id"]] and ids(tag="امتحان") == [a["id"]]
    assert ids(lecture_id=lec.id) == [a["id"]] and ids(subject_id=lec.subject_id) == [a["id"]] and ids(q="%") == []   # "%" is plain text, not a wildcard
    assert c.put(f"/api/notes/{a['id']}", json={"title": "الكلية", "body": "تعديل"}, headers=h).json()["tags"] == ["كلى", "امتحان"]   # no tags sent = keep
    assert c.put(f"/api/notes/{a['id']}", json={"title": "الكلية", "body": "تعديل", "tags": []}, headers=h).json()["tags"] == []
    assert c.post("/api/notes", json={"title": "x", "tags": [f"t{i}" for i in range(11)]}, headers=h).status_code == 422
    assert [t["tag"] for t in c.get("/api/notes/tags", headers=h).json()] == ["قلب"]
    r = c.get("/api/notes/review-file", headers=h)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"] and r.headers["content-type"].startswith("text/markdown")
    assert "# ملف المراجعة" in r.text and "القلب" in r.text and "تعديل" in r.text and r.text.index("ملاحظات عامة") < r.text.index("فسيولوجي") if "فسيولوجي" in r.text else True
    assert c.get("/api/notes/review-file", params={"tag": "ماوجود"}, headers=h).status_code == 404
    assert o.get("/api/notes", headers=oh).json() == [] and o.get("/api/notes/review-file", headers=oh).status_code == 404
