from __future__ import annotations
import pytest
from sqlalchemy import select

from app.lectures import video
from app.models import Lecture, Note
from test_quiz import ready_lecture
from conftest import make_user
from test_library import login

TS = "0:00 مقدمة عن الكلية.\n\n1:05 الكلية بتفلتر الدم وبتطلع البول بكميات منتظمة.\n\n1:02:30 الخلاصة والمراجعة النهائية للمحاضرة كلها."


@pytest.mark.parametrize("url,vid", [
    ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ"), ("https://youtu.be/dQw4w9WgXcQ?t=5", "dQw4w9WgXcQ"),
    ("https://m.youtube.com/shorts/dQw4w9WgXcQ", "dQw4w9WgXcQ"), ("http://youtube.com/watch?v=dQw4w9WgXcQ&list=x", "dQw4w9WgXcQ"),
    ("https://evil.com/watch?v=dQw4w9WgXcQ", None), ("https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ", None), ("javascript:alert(1)", None),
    ("https://www.youtube.com/watch?v=short", None), ("https://www.youtube.com/", None), ("", None)])
def test_video_id_only_for_real_youtube_links(url, vid):
    assert video.video_id(url) == vid


def test_timestamps_become_jump_links():
    u = video.canonical("dQw4w9WgXcQ")
    assert video.first_seconds("1:05 نص") == 65 and video.first_seconds("1:02:30 نص") == 3750 and video.first_seconds("نص بدون وقت") is None
    assert video.first_seconds("0:75 نص") is None
    links = video.segment_links(TS, u)
    assert links and all(v.startswith(u + "&t=") and v.endswith("s") for v in links.values())
    assert links[1].endswith("&t=0s")   # a segment links to its first timestamp


def test_youtube_lecture_endpoint(db):
    u = make_user(db, phone="01220000501"); make_user(db, phone="01220000502")
    c, h = login("01220000501"); o, oh = login("01220000502")
    sid = c.post("/api/subjects", json={"name": "فسيولوجي"}, headers=h).json()["id"]
    body = {"subject_id": sid, "url": "https://youtu.be/dQw4w9WgXcQ?t=9", "transcript": TS, "title": "كلى"}
    assert c.post("/api/lectures/youtube", json={**body, "url": "https://evil.com/x"}, headers=h).status_code == 422
    assert c.post("/api/lectures/youtube", json={**body, "transcript": "قصير"}, headers=h).status_code == 422
    assert o.post("/api/lectures/youtube", json=body, headers=oh).status_code == 422            # not their subject
    r = c.post("/api/lectures/youtube", json=body, headers=h)
    assert r.status_code == 201 and r.json()["source_url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ" and r.json()["new"]
    d = c.get(f"/api/lectures/{r.json()['id']}", headers=h).json()
    assert d["source_url"] and isinstance(d["video_links"], dict)
    assert c.post("/api/lectures/youtube", json=body, headers=h).json()["new"] is False        # same transcript is not stored twice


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
