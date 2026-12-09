"""Cards for the lecture itself: no concept typed, so the coverage is the whole lecture, not its first page.

The student's request was cards generated from the uploaded syllabus without typing a concept. The one-concept path
answers "what is this one thing", so it cannot serve that request: retrieval has to spread across the lecture and each
window is generated from its own segments.
"""
from __future__ import annotations

import json

from sqlalchemy import select

from app.models import Flashcard
from app.orchestration.agent import run_goal
from test_agent import mk_lecture
from conftest import FakeProvider, make_user
from test_library import login

# Twelve paragraphs, so retrieval has more than one window to spread over.
LONG = "\n\n".join(
    f"الفكرة رقم {i}: الكتلة الخيالية بتتقاس بوحدة اسمها زورب، والزورب بيتحسب من عدد اللمعان في الثانية عند الجهاز الأزرق."
    for i in range(1, 41)
)

CARD = {"cards": [{"front": "الزورب بيتحسب من إيه؟", "back": "من عدد اللمعان في الثانية", "cite": 1}]}


def test_auto_cards_spread_over_the_lecture_in_windows(db):
    user = make_user(db)
    lec = mk_lecture(db, user, LONG)
    lec.status = "ready"
    db.commit()
    provider = FakeProvider([json.dumps(CARD, ensure_ascii=False)] * 3)

    run = run_goal(db, provider, user, "flashcards_auto", "auto1", lec.id, {})

    assert run.status == "done", run.error
    assert provider.calls == 3, provider.calls                      # one call per window, not one for the lecture
    assert len({p[-200:] for p in provider.prompts}) == 3, "every window must carry different segments"
    cards = db.scalars(select(Flashcard)).all()
    assert cards and all(c.source == "ai" and c.lecture_id == lec.id for c in cards)


def test_auto_cards_on_a_short_lecture_use_one_window(db):
    user = make_user(db)
    lec = mk_lecture(db, user)
    lec.status = "ready"
    db.commit()
    provider = FakeProvider(json.dumps(CARD, ensure_ascii=False))

    run = run_goal(db, provider, user, "flashcards_auto", "auto2", lec.id, {})

    assert run.status == "done" and provider.calls == 1


def test_auto_cards_abstain_when_nothing_is_grounded(db):
    user = make_user(db)
    lec = mk_lecture(db, user)
    lec.status = "ready"
    db.commit()

    run = run_goal(db, FakeProvider("{}"), user, "flashcards_auto", "auto3", lec.id, {})

    assert run.status == "abstained"
    assert db.scalars(select(Flashcard)).all() == []


def test_endpoint_accepts_an_empty_concept_and_names_the_lecture(db, monkeypatch):
    user = make_user(db, phone="01270000009")
    lec = mk_lecture(db, user)
    lec.status = "ready"
    db.commit()
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(json.dumps(CARD, ensure_ascii=False)))
    client, headers = login("01270000009")

    r = client.post(f"/api/lectures/{lec.id}/flashcards/generate", json={"concept": "", "request_id": "auto-a"}, headers=headers)

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["saved"] >= 1
    assert body["anchor_kind"] == "lecture" and body["anchor"] == lec.title


def test_auto_abstain_message_does_not_quote_a_concept(db, monkeypatch):
    user = make_user(db, phone="01270000010")
    lec = mk_lecture(db, user)
    lec.status = "ready"
    db.commit()
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider("{}"))
    client, headers = login("01270000010")

    r = client.post(f"/api/lectures/{lec.id}/flashcards/generate", json={"concept": "", "request_id": "auto-b"}, headers=headers)

    assert r.status_code == 422
    message = r.json()["detail"]["message"]
    assert "«»" not in message and "«" not in message, message
