"""A training dataset may not read a student's content without their explicit, stored consent.

The owner's rule (Dec 8, 2026): lecture content is used at retrieval and answer time only. The first dataset is
built from approved sources with a licence and a credit line; a student's own rows are readable only through the
opt-in path, which is empty until the student turns it on.
"""
from __future__ import annotations

import json
import re

import pytest
from sqlalchemy import event

from app.knowledge import training
from app.models import ChatMessage, Lecture, Subject
from conftest import make_user
from test_knowledge_api import SOURCE, published
from test_library import login

FORBIDDEN_REF = re.compile(r"\b(?:from|join)\s+(?:%s)\b" % "|".join(training.FORBIDDEN_TABLES), re.I)


def test_a_source_only_dataset_build_never_reads_a_student_table(db):
    make_user(db, phone="01280090201", role="admin"); db.commit()
    ac, ah = login("01280090201")
    published(ac, ah)
    seen: list[str] = []

    def spy(conn, cursor, statement, params, context, executemany):  # noqa: ANN001, ANN202
        seen.append(statement)

    engine = db.get_bind()
    event.listen(engine, "before_cursor_execute", spy)
    try:
        out = training.build_dataset(db, faculty_id="pharmacy")
    finally:
        event.remove(engine, "before_cursor_execute", spy)
    assert out["sources_only"] is True and out["candidates"] >= 1
    assert seen, "the build must actually query the database"
    for statement in seen:
        assert not FORBIDDEN_REF.search(statement), statement


def test_the_dataset_module_does_not_even_import_the_lecture_model():
    import pathlib
    src = pathlib.Path(training.__file__).read_text(encoding="utf-8")
    assert "import Lecture" not in src and "models import Lecture" not in src
    assert "lectures" in training.FORBIDDEN_TABLES


def test_a_student_row_is_exported_only_after_explicit_consent(db):
    u = make_user(db, phone="01280090211")
    s = Subject(user_id=u.id, name="مادة"); db.add(s); db.flush()
    lec = Lecture(user_id=u.id, subject_id=s.id, title="محاضرة", source="text", status="ready", transcript="نص المحاضرة")
    db.add(lec); db.flush()
    q = ChatMessage(lecture_id=lec.id, user_id=u.id, role="user", content="إيه وظيفة الصمام؟")
    db.add(q); db.flush()
    a = ChatMessage(lecture_id=lec.id, user_id=u.id, role="assistant", content="بيمنع رجوع الدم.")
    db.add(a); db.flush()
    from app.models import QaFeedback
    db.add(QaFeedback(message_id=a.id, user_id=u.id, rating="up")); db.commit()
    assert training.consent_on(u) is False
    assert training.student_examples(db, u) == []            # default: nothing leaves the student's account
    training.set_consent(db, u, True); db.commit()
    assert training.consent_on(u) is True and len(training.student_examples(db, u)) == 1


def test_consent_is_stored_through_the_api_and_off_until_turned_on(db):
    make_user(db, phone="01280090221"); db.commit()
    c, h = login("01280090221")
    assert c.get("/api/account/ai-training-consent").json()["allow"] is False
    assert c.put("/api/account/ai-training-consent", json={"allow": True}, headers=h).json()["allow"] is True
    assert c.get("/api/account/ai-training-consent").json()["allow"] is True
    assert c.put("/api/account/ai-training-consent", json={"allow": False}, headers=h).json()["allow"] is False


def test_a_pair_without_a_published_source_or_output_is_refused(db, tmp_path):
    make_user(db, phone="01280090231", role="admin"); db.commit()
    path = tmp_path / "pairs.jsonl"
    path.write_text("\n".join([
        json.dumps({"source_id": 999, "input": "نص", "output": "تبسيط", "task": "simplify"}, ensure_ascii=False),
        json.dumps({"source_id": 1, "input": "نص", "output": "  ", "task": "simplify"}, ensure_ascii=False),
    ]), encoding="utf-8")
    assert training.approved_pairs(str(path), db) == []


def test_a_licence_that_is_not_allowed_never_becomes_training_material(db):
    from app.models import MedicalSource
    db.add(MedicalSource(title="مصدر", licence="cc-by-nc-sa", attribution="x", checksum="c1", status="published", faculties=["*"], chars=1, chunks=1))
    db.commit()
    assert training.source_examples(db) == []
