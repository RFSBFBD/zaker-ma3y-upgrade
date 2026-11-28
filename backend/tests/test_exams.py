from fastapi.testclient import TestClient
from sqlalchemy import select, func

from app.learning import emphasis
from app.main import app
from app.models import ExamRef, Subject
from test_quiz import ready_lecture
from conftest import make_user

EXAM = """1) الزورب بيتحسب ازاي في الجهاز الخيالي؟

2) اذكر مثال على اللمعان في الثانية

3) سؤال مالوش علاقة بحاجة خالص هنا بالمحاضرة"""


def login(phone):
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"phone": phone, "password": "password123"})
    return c, {"x-csrf-token": r.json()["csrf"]}


def test_split_and_counts_are_plain_counts_with_small_sample_flag():
    assert len(emphasis.split_questions(EXAM)) == 3
    r = emphasis.analyse([("امتحان 2023", EXAM)], ["الزورب", "اللمعان", "الوحدات"])
    got = {c["concept"]: c["questions"] for c in r["concepts"]}
    assert got == {"الزورب": 1, "اللمعان": 1} and r["no_match"] == ["الوحدات"]
    assert r["total_questions"] == 3 and r["small_sample"] is True and r["exams"] == 1
    assert r["concepts"][0]["examples"][0]["exam"] == "امتحان 2023"


def test_emphasis_endpoint_uses_only_own_same_subject_exams(db):
    u = make_user(db, phone="01012300031"); lec = ready_lecture(db, u)
    o = make_user(db, phone="01012300032"); osub = Subject(user_id=o.id, name="x"); db.add(osub); db.commit()
    a, ha = login("01012300031"); b, hb = login("01012300032")
    assert a.get(f"/api/lectures/{lec.id}/emphasis").json()["total_questions"] == 0      # no exams yet: no claim
    r = a.post("/api/exams", json={"subject_id": lec.subject_id, "title": "امتحان 2023", "lecturer": "د. س", "body": EXAM}, headers=ha)
    assert r.status_code == 201 and r.json()["questions"] == 3
    # the other student's exam in their own subject never shows up for this student, and vice versa
    b.post("/api/exams", json={"subject_id": osub.id, "title": "امتحان تاني", "body": EXAM + "\n\n4) سؤال عن الوحدات في الجهاز الخيالي"}, headers=hb)
    j = a.get(f"/api/lectures/{lec.id}/emphasis").json()
    assert j["exams"] == 1 and j["basis"] == "your_own_pasted_exams_same_subject" and "الوحدات" not in [c["concept"] for c in j["concepts"]]
    assert b.get(f"/api/lectures/{lec.id}/emphasis").status_code == 404                   # not their lecture
    assert [e["title"] for e in b.get("/api/exams").json()] == ["امتحان تاني"]


def test_exam_validation_quota_csrf_delete_and_account_erasure(db):
    u = make_user(db, phone="01012300033"); lec = ready_lecture(db, u)
    a, h = login("01012300033")
    ok = {"subject_id": lec.subject_id, "title": "امتحان", "body": EXAM}
    assert a.post("/api/exams", json=ok).status_code == 403
    assert a.post("/api/exams", json={**ok, "title": "x"}, headers=h).status_code == 422
    assert a.post("/api/exams", json={**ok, "body": "قصير"}, headers=h).status_code == 422
    assert a.post("/api/exams", json={**ok, "body": "س" * 60_001}, headers=h).status_code == 422
    assert a.post("/api/exams", json={**ok, "subject_id": 99999}, headers=h).status_code == 404
    u.quota_bytes = 10; db.commit()
    assert a.post("/api/exams", json=ok, headers=h).status_code == 409
    u.quota_bytes = None; db.commit()
    eid = a.post("/api/exams", json=ok, headers=h).json()["id"]
    assert a.delete(f"/api/exams/{eid}", headers=h).status_code == 204
    a.post("/api/exams", json=ok, headers=h)
    assert a.post("/api/me/delete", json={"password": "password123", "confirm": "احذف حسابي"}, headers=h).status_code == 204
    from conftest import purge_now
    from sqlalchemy import select as _sel
    from app.models import User as _U
    purge_now(db, db.scalar(_sel(_U.id).where(_U.name == "طالب تجريبي", _U.deleted_at.is_not(None))))
    assert db.scalar(select(func.count()).select_from(ExamRef)) == 0


def test_glued_arabic_prefixes_still_match():
    r = emphasis.analyse([("e", "1) اشرح العلاقة بين الزورب والوحدات في القياس بالجهاز")], ["الوحدات", "الجهاز", "الزورب"])
    assert {c["concept"] for c in r["concepts"]} == {"الوحدات", "الجهاز", "الزورب"}
