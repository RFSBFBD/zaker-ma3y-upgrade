from __future__ import annotations
from app.lectures import service
from app.models import ChatMessage
from conftest import LECTURE, make_user
from test_library import login


def test_analytics_counts_students_without_exposing_them(db):
    """The admin sees how many students reached each step, never who they are or what they wrote."""
    make_user(db, phone="01280000001", role="admin")
    u = make_user(db, phone="01280000002", name="طالب سري")
    sub = service.create_subject(db, u, "مادة")
    lec, _ = service.ingest(db, u, sub.id, "محاضرة", LECTURE.encode())
    lec.status = "ready"
    db.add(ChatMessage(lecture_id=lec.id, user_id=u.id, role="user", content="سؤال سري جوه محاضرته"))
    db.commit()
    ac, ah = login("01280000001")
    r = ac.get("/api/admin/analytics?days=7")
    assert r.status_code == 200, r.text
    j = r.json()
    steps = {s["step"]: s["students"] for s in j["funnel"]}
    assert j["students_total"] == 1
    assert steps == {"signed_up": 1, "uploaded_lecture": 1, "lecture_ready": 1, "asked_question": 1, "reviewed_flashcard": 0}
    assert j["funnel"][0]["dropped_after"] == 0 and j["funnel"][-2]["dropped_after"] == 1     # where they stopped
    assert j["totals"]["lectures"] == 1 and j["totals"]["questions"] == 1
    assert j["daily"] and sum(d["signups"] for d in j["daily"]) == 2
    for secret in ("01280000002", "طالب سري", "سؤال سري"):     # no phone, no name, no content
        assert secret not in r.text
    sc, _ = login("01280000002")
    assert sc.get("/api/admin/analytics").status_code == 403
