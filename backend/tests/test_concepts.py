"""Concept extraction on a lecture that is a real list — the production case of lecture 20 (2026-12-08).

The lecture is 44 paragraphs of the form «العضلة 1 تنشأ من الحوض وترتكز على الضلع 1…». The model returned a map of
4 topics plus one node per muscle, so the lecture had 40 "concepts" («عضلة 1» … «عضلة 36»), the progress screen listed
36 useless ones, `POST /api/lectures/20/quiz` answered 422 and `flashcards/generate` answered 422 unknown_concept.

Both halves are pinned here: the map is read as topics (condense_map, applied whenever a map is read, so a lecture
processed before the fix is fixed too), and a concept with no support of its own widens to its topic, the nearest topic,
then the lecture instead of refusing the student.
"""
from __future__ import annotations
import json
import pytest
from sqlalchemy import select

from app.learning import mastery
from app.models import Mastery, QuizItem
from app.orchestration.agent import PACK_INSTRUCTIONS, run_goal
from app.orchestration.study import (condense_map, item_label, label_covers, norm_label, parse_pack, retrieve,
                                    segment_transcript)
from test_agent import mk_lecture
from conftest import FakeProvider, make_user
from test_library import login

# ---- the real lecture (lecture 20, uploaded 16:27 EET on 2026-12-08) -------------------------------------------------
LIST_LECTURE = "\n".join(
    f"الفقرة {i}: في تشريح البطن، العضلة {i} تنشأ من الحوض وترتكز على الضلع {i}، ويعصبها العصب القطني {i}. "
    f"الفحص السريري رقم {i * 3} يقيس قوة جدار البطن، والقيمة الطبيعية 4 من 5. الملاحظة رقم {i * 13} تخص التنفس البطني العميق."
    for i in range(1, 45))

# ---- the map the model actually returned for it (read from the live lecture page): 4 topics + one node per muscle ---
REAL_NODES = [
    {"id": "t1", "label": "عضلات البطن", "parent": "root"},
    {"id": "t2", "label": "العضلات (37‑44)", "parent": "root"},
    {"id": "t3", "label": "الفحوص السريرية", "parent": "root"},
    {"id": "t4", "label": "الملاحظات التنفسية", "parent": "root"},
] + [{"id": f"m{i}", "label": f"عضلة {i}", "parent": "t1"} for i in range(1, 37)]
REAL_PACK = {
    "summary": [{"text": "جميع العضلات البطنية تنشأ من الحوض وتُثبت على الضلع المقابل لها", "cites": [1], "important": True}],
    "explanation": [{"title": "عضلات البطن", "text": "العضلة تنشأ من الحوض وترتكز على الضلع ويعصبها العصب القطني", "cites": [1]}],
    "map": {"root": "تشريح البطن", "nodes": REAL_NODES},
    "brainstorm": ["إيه علاقة العصب القطني بعضلات البطن؟"],
}
TOPICS = ["عضلات البطن", "العضلات (37‑44)", "الفحوص السريرية", "الملاحظات التنفسية"]


def list_lecture(db, u):
    lec = mk_lecture(db, u, transcript=LIST_LECTURE)
    lec.pack, lec.status = json.loads(json.dumps(REAL_PACK, ensure_ascii=False)), "ready"
    db.commit()
    return lec


def quiz_reply(concept_words: str) -> str:
    """A grounded question about the segments the run actually retrieved (so the test never guesses segment numbers)."""
    hits = retrieve(segment_transcript(LIST_LECTURE), concept_words, 3)
    return json.dumps({"question": "العضلة في المحاضرة تنشأ من إيه؟", "options": ["الحوض", "الوتر", "العصب", "الضلع"],
                       "answer_idx": 0, "explanation": "العضلة تنشأ من الحوض وترتكز على الضلع ويعصبها العصب القطني",
                       "cites": [hits[0].n]}, ensure_ascii=False)


# ---------------------------------------------------------------- the map is read as topics
def test_the_live_lecture_had_forty_concepts_and_now_has_four():
    before = [n["label"] for n in REAL_NODES]
    assert len(before) == 40 and before.count("عضلة 17") == 1          # the measured production state
    after = [n["label"] for n in condense_map(REAL_NODES, "تشريح البطن")]
    assert after == TOPICS                                              # one node per muscle is gone
    assert not any(item_label(x) for x in after if x != "العضلات (37‑44)")   # a topic, not a list row


def test_a_folded_topic_keeps_its_items_for_retrieval():
    nodes = condense_map(REAL_NODES, "تشريح البطن")
    belly = next(n for n in nodes if n["label"] == "عضلات البطن")
    assert len(belly["members"]) == 36 and "عضلة 17" in belly["members"]


def test_numbered_items_with_no_topic_above_them_become_one_topic():
    nodes = [{"id": f"x{i}", "label": f"عضلة {i}", "parent": "root"} for i in range(1, 9)]
    out = condense_map(nodes, "")
    assert [n["label"] for n in out] == ["عضلة 1‑8"] and out[0]["parent"] == "root" and len(out[0]["members"]) == 8


def test_two_items_or_one_range_node_are_left_alone():
    assert [n["label"] for n in condense_map([{"id": "a", "label": "عضلة 1", "parent": "root"},
                                              {"id": "b", "label": "عضلة 2", "parent": "root"}], "")] == ["عضلة 1", "عضلة 2"]
    one = [{"id": "r", "label": "العضلات (37‑44)", "parent": "root"}, {"id": "k", "label": "الفحوص السريرية", "parent": "root"}]
    assert [n["label"] for n in condense_map(one, "")] == ["العضلات (37‑44)", "الفحوص السريرية"]


# ---- the second live lecture (id 40, uploaded 18:41 EET on 2026-12-08): the new prompt made the model name its
# sub-topics as ranges, and «عضلات البطن (37‑44)» arrived with two numbered children inside its own range, so the page
# drew six units instead of four: the topic plus a list of two hanging under it.
RANGE_NODES = [
    {"id": "r1", "label": "عضلات البطن", "parent": "root"},
    {"id": "r2", "label": "قوة جدار البطن", "parent": "root"},
    {"id": "r3", "label": "التنفس البطني العميق", "parent": "root"},
    {"id": "r4", "label": "عضلات البطن (37‑44)", "parent": "root"},
] + [{"id": f"s{i}", "label": f"عضلات {lo}‑{hi}", "parent": "r1"}
     for i, (lo, hi) in enumerate([(1, 12), (13, 24), (25, 36)])] + [
    {"id": "s4", "label": "العضلات 37‑38", "parent": "r4"},
    {"id": "s5", "label": "العضلات 39‑44", "parent": "r4"},
]
RANGE_TOPICS = ["عضلات البطن", "قوة جدار البطن", "التنفس البطني العميق", "عضلات البطن (37‑44)"]


def range_lecture(db, u):
    lec = mk_lecture(db, u, transcript=LIST_LECTURE)
    lec.pack = {"summary": REAL_PACK["summary"], "explanation": REAL_PACK["explanation"],
                "map": {"root": "تشريح جدار البطن", "nodes": RANGE_NODES}, "brainstorm": []}
    lec.status = "ready"
    db.commit()
    return lec


def test_a_range_parent_that_spans_its_children_is_the_topic():
    nodes = condense_map(RANGE_NODES, "تشريح جدار البطن")
    assert [n["label"] for n in nodes] == RANGE_TOPICS                    # six units on the live page, four now
    belly = next(n for n in nodes if n["label"] == RANGE_TOPICS[3])
    assert belly["members"] == ["العضلات 37‑38", "العضلات 39‑44"] and belly["parent"] == "root"
    assert not any(n["label"] == "العضلات 37‑38" for n in nodes)          # the list of two is not a topic of its own


def test_a_range_parent_does_not_swallow_a_child_outside_its_range():
    nodes = [{"id": "p", "label": "العضلات (37‑44)", "parent": "root"},
             {"id": "k1", "label": "عضلة 45", "parent": "p"}, {"id": "k2", "label": "عضلة 46", "parent": "p"}]
    assert [n["label"] for n in condense_map(nodes, "")] == ["العضلات (37‑44)", "عضلة 45", "عضلة 46"]
    three = nodes + [{"id": "k3", "label": "عضلة 47", "parent": "p"}]
    out = condense_map(three, "")
    assert [n["label"] for n in out] == ["العضلات (37‑44)", "عضلة 45‑47"] and out[1]["parent"] == "p"
    one = [{"id": "p", "label": "العضلات (37‑44)", "parent": "root"}, {"id": "k", "label": "العضلة 40", "parent": "p"}]
    assert [n["label"] for n in condense_map(one, "")] == ["العضلات (37‑44)"]


def test_a_member_of_a_range_topic_is_answered_about_that_topic(db, monkeypatch):
    u = make_user(db, phone="01280000017"); lec = range_lecture(db, u)
    assert mastery.concepts_of(lec) == RANGE_TOPICS
    assert mastery.canonical_concept(lec, "العضلات 39‑44") == RANGE_TOPICS[3]
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(quiz_reply("عضلات البطن")))
    c, h = login("01280000017")
    r = c.post(f"/api/lectures/{lec.id}/quiz", json={"concept": "العضلات 37‑38", "request_id": "q-range"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["anchor"] == RANGE_TOPICS[3] and r.json()["anchor_kind"] == "group"


def test_a_number_inside_a_range_member_resolves_to_its_topic():
    assert label_covers("العضلات 37‑44", "عضلة 40") is True
    assert label_covers("العضلات 37‑44", "العضلة ٤٤") is True           # Arabic-Indic digits, singular head
    assert label_covers("العضلات 37‑44", "عضلة 50") is False            # outside the range
    assert label_covers("الفحص 37‑44", "عضلة 40") is False              # a different list, same number
    assert label_covers("عضلات البطن", "عضلة 40") is False               # a topic with no range covers nothing


def test_a_number_inside_a_range_lands_on_its_topic(db):
    u = make_user(db); lec = range_lecture(db, u)
    assert mastery.canonical_concept(lec, "عضلة 40") == RANGE_TOPICS[3]
    assert mastery.canonical_concept(lec, "عضلة 5") == RANGE_TOPICS[0]   # inside the folded member «عضلات 1‑12»
    assert mastery.canonical_concept(lec, "عضلة 50") is None             # no range of this lecture covers it
    m = mastery.record(db, u.id, lec, "عضلة 40", True)                   # used to raise unknown_concept
    assert m.concept == RANGE_TOPICS[3]


def test_quiz_and_progress_on_a_number_inside_a_range(db, monkeypatch):
    u = make_user(db, phone="01280000018"); lec = range_lecture(db, u)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(quiz_reply("عضلة 40")))
    c, h = login("01280000018")
    r = c.post(f"/api/lectures/{lec.id}/quiz", json={"concept": "عضلة 40", "request_id": "q-inrange"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["anchor"] == RANGE_TOPICS[3] and body["anchor_kind"] == "group" and "عضلة 40" in body["note"]
    ok = c.post(f"/api/lectures/{lec.id}/progress", json={"concept": "عضلة 40", "correct": True}, headers=h)
    assert ok.status_code == 200, ok.text                                  # this call used to be 422
    assert [i["concept"] for i in ok.json()["items"] if i["seen"]] == [RANGE_TOPICS[3]]
    out = c.post(f"/api/lectures/{lec.id}/progress", json={"concept": "عضلة 50", "correct": True}, headers=h)
    assert out.status_code == 422 and out.json()["detail"]["code"] == "unknown_concept"


def test_a_real_topic_that_ends_in_a_number_is_not_a_list_item():
    assert item_label("الأضلاع والفقرة الصدرية") is None
    assert item_label("العضلة القطنية الكبيرة عند الحوض 5") is None      # a long phrase, not a row
    assert item_label("عضلة ١٢") == ("عضلة", 12, 12)                     # Arabic-Indic digits are the same number


def test_the_title_is_not_a_concept_and_duplicates_are_one_node():
    nodes = [{"id": "a", "label": "تشريح البطن", "parent": "root"}, {"id": "b", "label": "عضلات البطن", "parent": "a"},
             {"id": "c", "label": "عضلات  البطن", "parent": "root"}]
    out = condense_map(nodes, "تشريح البطن")
    assert [n["label"] for n in out] == ["عضلات البطن"] and out[0]["parent"] == "root"


def test_parse_pack_keeps_a_long_list_whole_instead_of_cutting_it_at_forty():
    """The old cap dropped every node after the 40th, so the items that came after the list vanished from the map."""
    nodes = [{"id": f"n{i}", "label": f"عضلة {i}", "parent": "root"} for i in range(1, 45)]
    raw = json.dumps({"summary": REAL_PACK["summary"], "explanation": REAL_PACK["explanation"],
                      "map": {"root": "تشريح البطن", "nodes": nodes}, "brainstorm": []}, ensure_ascii=False)
    pack = parse_pack(raw, segment_transcript(LIST_LECTURE))
    assert pack and len(pack.map.nodes) == 44
    assert [n["label"] for n in condense_map([x.model_dump() for x in pack.map.nodes], "تشريح البطن")] == ["عضلة 1‑44"]


def test_the_prompt_asks_for_topics_not_items():
    assert "ممنوع عقدة لكل عنصر" in PACK_INSTRUCTIONS and "على مستوى الموضوع" in PACK_INSTRUCTIONS


# ---------------------------------------------------------------- progress lands on topics
def test_progress_counts_topics_and_an_item_marks_its_topic(db):
    u = make_user(db); lec = list_lecture(db, u)
    assert mastery.concepts_of(lec) == TOPICS
    m = mastery.record(db, u.id, lec, "عضلة 5", True)          # what the page sent before the fix
    assert m.concept == "عضلات البطن"
    p = mastery.progress(db, u.id, lec)
    assert p["total"] == 4 and [i["concept"] for i in p["items"] if i["seen"]] == ["عضلات البطن"]


def test_progress_keeps_a_row_recorded_on_an_item_before_the_fix(db):
    from datetime import datetime, timezone
    u = make_user(db); lec = list_lecture(db, u)
    db.add(Mastery(user_id=u.id, lecture_id=lec.id, concept="عضلة 9", box=3, right=3, wrong=0,
                   due_at=datetime.now(timezone.utc)))
    db.commit()
    p = mastery.progress(db, u.id, lec)
    belly = next(i for i in p["items"] if i["concept"] == "عضلات البطن")
    assert belly["seen"] is True and belly["box"] == 3 and p["mastered"] == 1


def test_a_name_from_another_lecture_is_still_refused_by_the_progress_route(db):
    u = make_user(db); lec = list_lecture(db, u)
    with pytest.raises(ValueError):
        mastery.record(db, u.id, lec, "حاجة مش موجودة خالص", True)


# ---------------------------------------------------------------- the quiz and the cards never refuse a concept
def test_quiz_on_a_list_item_returns_a_question_about_its_topic(db, monkeypatch):
    u = make_user(db, phone="01280000011"); lec = list_lecture(db, u)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(quiz_reply("عضلات البطن")))
    c, h = login("01280000011")
    r = c.post(f"/api/lectures/{lec.id}/quiz", json={"concept": "عضلة 5", "request_id": "q-list"}, headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["concept"] == "عضلات البطن" and body["anchor_kind"] == "group"
    assert "عضلة 5" in body["note"] and "عضلات البطن" in body["note"]
    assert db.scalar(select(QuizItem)).concept == "عضلات البطن"


def test_quiz_on_a_concept_that_is_not_in_the_lecture_falls_back_instead_of_422(db, monkeypatch):
    u = make_user(db, phone="01280000012"); lec = list_lecture(db, u)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(quiz_reply("عضلات البطن")))
    c, h = login("01280000012")
    r = c.post(f"/api/lectures/{lec.id}/quiz", json={"concept": "حاجة مش موجودة خالص", "request_id": "q-none"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["anchor_kind"] in ("nearest", "lecture") and r.json()["note"]


def test_flashcards_on_a_list_item_are_saved_under_the_topic(db, monkeypatch):
    u = make_user(db, phone="01280000013"); lec = list_lecture(db, u)
    hits = retrieve(segment_transcript(LIST_LECTURE), "عضلات البطن", 3)
    reply = json.dumps({"cards": [{"front": "العضلة تنشأ من إيه؟", "back": "من الحوض وترتكز على الضلع",
                                   "cite": hits[0].n}]}, ensure_ascii=False)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(reply))
    c, h = login("01280000013")
    r = c.post(f"/api/lectures/{lec.id}/flashcards/generate", json={"concept": "عضلة 12", "request_id": "c-list"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["saved"] == 1 and r.json()["anchor"] == "عضلات البطن" and r.json()["anchor_kind"] == "group"


def test_flashcards_on_an_unknown_concept_are_not_unknown_concept(db, monkeypatch):
    u = make_user(db, phone="01280000014"); lec = list_lecture(db, u)
    hits = retrieve(segment_transcript(LIST_LECTURE), "عضلات البطن", 3)
    reply = json.dumps({"cards": [{"front": "العضلة تنشأ من إيه؟", "back": "من الحوض وترتكز على الضلع",
                                   "cite": hits[0].n}]}, ensure_ascii=False)
    monkeypatch.setattr("app.api.student.get_provider", lambda: FakeProvider(reply))
    c, h = login("01280000014")
    r = c.post(f"/api/lectures/{lec.id}/flashcards/generate", json={"concept": "made up", "request_id": "c-none"}, headers=h)
    assert r.status_code == 200 and r.json()["anchor_kind"] in ("nearest", "lecture")


def test_the_lecture_page_draws_the_same_topics_the_progress_list_shows(db):
    u = make_user(db, phone="01280000015"); lec = list_lecture(db, u)
    c, _ = login("01280000015")
    pack = c.get(f"/api/lectures/{lec.id}").json()["pack"]
    assert [n["label"] for n in pack["map"]["nodes"]] == TOPICS
    assert db.get(type(lec), lec.id).pack["map"]["nodes"] == REAL_NODES     # the stored map is never rewritten


def test_a_lecture_with_no_pack_still_returns_no_pack(db):
    """The page treats a missing pack as "not processed yet"; folding must not turn null into an empty object."""
    u = make_user(db, phone="01280000016"); lec = mk_lecture(db, u)      # status processing, pack None
    c, _ = login("01280000016")
    assert c.get(f"/api/lectures/{lec.id}").json()["pack"] is None
