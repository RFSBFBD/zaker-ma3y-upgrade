from __future__ import annotations
import json
from app.models import SharedAnswer, QaCache
from conftest import make_user
from test_library import login


def test_export_has_only_published_licence_clean_rows_and_no_student_data_and_is_admin_only(db):
    adm = make_user(db, phone="01277770075", role="admin"); st = make_user(db, phone="01277770076")
    for status, q in (("published", "سؤال منشور؟"), ("draft", "سؤال مسودة؟"), ("retired", "سؤال ملغي؟")):
        db.add(SharedAnswer(faculties=["*"], question=q, answer="جواب", license="CC-BY-4.0", attribution="مؤلف", source_url="https://example.org/x", status=status, from_cache_id=999))
    db.commit()
    c, h = login("01277770075")
    r = c.get("/api/admin/export/qa.jsonl", headers=h)
    assert r.status_code == 200 and "ndjson" in r.headers["content-type"]
    rows = [json.loads(x) for x in r.text.strip().split("\n")]
    pub = [x for x in rows if x["question"] == "سؤال منشور؟"]
    assert len(pub) == 1 and not any(x["question"] in ("سؤال مسودة؟", "سؤال ملغي؟") for x in rows)
    assert set(pub[0]) == {"question", "answer", "faculties", "license", "attribution", "source_url"}   # no user ids, no cache ids
    cs, hs = login("01277770076")
    assert cs.get("/api/admin/export/qa.jsonl", headers=hs).status_code in (401, 403)
