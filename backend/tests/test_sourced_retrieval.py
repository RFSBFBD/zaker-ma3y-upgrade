"""Which of the student's own segments the sourced answer is allowed to see.

Three separate reasons a sentence that is really in the lecture used to be missed: the question names a concept the
content map already knows, the question is worded differently from the lecture, or the question is in another
language. Each has its own test here, plus the guarantee that every one of them degrades to the old word search.
"""
from __future__ import annotations

import json

import pytest

from app.core.settings_store import get_setting, set_setting
from app.orchestration import embed
from app.orchestration.study import tokenize
from conftest import FakeProvider, make_user
from test_library import login
from test_quiz import ready_lecture

ASK = "إيه المفهوم الرابع؟"
ANSWER_L2 = {"sentences": [{"text": "الزورب بيتحسب من عدد اللمعان في الثانية", "refs": ["L2"]}], "abstain": False}
ANSWER_L1 = {"sentences": [{"text": "الكتلة الخيالية بتتقاس بوحدة اسمها زورب", "refs": ["L1"]}], "abstain": False}
CROSS = {"sentences": [{"text": "The Zorb is computed from the number of glimmers per second.", "refs": ["L1"]}], "abstain": False}
JUDGE_OK = {"supported": True, "contradicted": False}
JUDGE_NO = {"supported": False, "contradicted": False}


_rid = iter(range(1, 1000))


def ask(client, headers, lec, q=ASK):
    return client.post(f"/api/lectures/{lec.id}/ask-sourced", json={"question": q, "request_id": f"r{next(_rid)}"},
                       headers=headers)


def lecture_with_map(db, phone, pack):
    u = make_user(db, phone=phone)
    lec = ready_lecture(db, u)
    lec.pack = pack
    db.commit()
    return lec, login(phone)


# ---------------------------------------------------------------- (ب) the dialect form and the lecture's wording
def test_a_single_letter_prefix_finds_the_same_word():
    assert "تنشا" in tokenize("بتنشأ")
    assert set(tokenize("بتنشأ")) & set(tokenize("تنشأ")) == {"تنشا"}


def test_a_short_word_is_not_split():
    assert tokenize("بيت") == ["بيت"]          # three letters: no prefix stripping, so «بيت» stays «بيت»


# ---------------------------------------------------------------- (ج) a concept asked for by name
def test_a_concept_named_in_the_content_map_is_offered_even_when_its_words_are_not_in_the_segment(db, monkeypatch):
    pack = {"summary": [], "brainstorm": [], "map": {"root": "r", "nodes": []},
            "explanation": [{"title": "المفهوم الرابع", "text": "الزورب", "cites": [1]}]}
    lec, (client, headers) = lecture_with_map(db, "01280090511", pack)
    p = FakeProvider(json.dumps(ANSWER_L1, ensure_ascii=False))
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)
    r = ask(client, headers, lec)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["abstained"] is False
    assert any(s["kind"] == "lecture" and s["n"] == 1 for s in body["sources"])


def test_without_the_map_entry_the_same_question_abstains(db, monkeypatch):
    pack = {"summary": [], "brainstorm": [], "map": {"root": "r", "nodes": []}, "explanation": []}
    lec, (client, headers) = lecture_with_map(db, "01280090512", pack)
    p = FakeProvider(json.dumps(ANSWER_L1, ensure_ascii=False))
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)
    body = ask(client, headers, lec).json()
    assert body["abstained"] is True and body["sentences"] == []
    assert p.calls == 0        # nothing was retrieved, so no model call was paid for


# ---------------------------------------------------------------- (أ) the embedding ranking, and its fallback
def test_the_embedding_ranking_is_used_when_it_is_available(db, monkeypatch):
    lec, (client, headers) = lecture_with_map(db, "01280090513",
                                              {"summary": [], "brainstorm": [], "map": {"root": "r", "nodes": []}, "explanation": []})
    p = FakeProvider(json.dumps(ANSWER_L1, ensure_ascii=False))
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)

    def fake_hybrid(db_, lecture, segs, question, lexical, k):
        return [segs[0]]     # the words found nothing; the embedding ranking found the segment

    monkeypatch.setattr(embed, "hybrid_hits", fake_hybrid)
    body = ask(client, headers, lec).json()
    assert body["abstained"] is False
    assert any(s["kind"] == "lecture" and s["n"] == 1 for s in body["sources"])


def test_when_embeddings_are_unavailable_the_word_search_still_answers(db, monkeypatch):
    lec, (client, headers) = lecture_with_map(db, "01280090514",
                                              {"summary": [], "brainstorm": [], "map": {"root": "r", "nodes": []}, "explanation": []})
    p = FakeProvider(json.dumps(ANSWER_L1, ensure_ascii=False))
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)
    monkeypatch.setattr(embed, "hybrid_hits", lambda *a, **k: None)   # no key, quota, network: word search only
    body = ask(client, headers, lec).json()
    assert body["abstained"] is True          # the same question the embedding ranking answered above
    assert p.calls == 0

    body = ask(client, headers, lec, "الكتلة الخيالية بتتقاس بإيه؟").json()
    assert body["abstained"] is False          # a question the words do cover still works
    assert any(s["kind"] == "lecture" for s in body["sources"])


# ---------------------------------------------------------------- (د) another language, behind a switch
def test_the_cross_language_switch_is_off_by_default(db):
    assert get_setting(db, "sourced_cross_language") == "0"


def test_with_the_switch_off_an_english_answer_over_an_arabic_segment_is_not_shown(db, monkeypatch):
    lec, (client, headers) = lecture_with_map(db, "01280090515",
                                              {"summary": [], "brainstorm": [], "map": {"root": "r", "nodes": []}, "explanation": []})
    p = FakeProvider([json.dumps(CROSS, ensure_ascii=False), json.dumps(JUDGE_OK)])
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)
    body = ask(client, headers, lec, "إيه علاقة الزورب باللمعان؟").json()
    assert body["abstained"] is True
    assert p.calls == 1        # the answer call only: no judge call was paid for


def test_with_the_switch_on_the_judge_decides_and_keeps_a_supported_sentence(db, monkeypatch):
    lec, (client, headers) = lecture_with_map(db, "01280090516",
                                              {"summary": [], "brainstorm": [], "map": {"root": "r", "nodes": []}, "explanation": []})
    set_setting(db, "sourced_cross_language", "1"); db.commit()
    p = FakeProvider([json.dumps(CROSS, ensure_ascii=False), json.dumps(JUDGE_OK)])
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)
    body = ask(client, headers, lec, "إيه علاقة الزورب باللمعان؟").json()
    assert body["abstained"] is False
    assert any("Zorb" in s["text"] for s in body["sentences"])
    assert p.calls == 2        # one answer call, one judge call


def test_with_the_switch_on_a_judge_that_says_no_still_abstains(db, monkeypatch):
    lec, (client, headers) = lecture_with_map(db, "01280090517",
                                              {"summary": [], "brainstorm": [], "map": {"root": "r", "nodes": []}, "explanation": []})
    set_setting(db, "sourced_cross_language", "1"); db.commit()
    p = FakeProvider([json.dumps(CROSS, ensure_ascii=False), json.dumps(JUDGE_NO)])
    monkeypatch.setattr("app.api.knowledge.get_provider", lambda: p)
    body = ask(client, headers, lec, "إيه علاقة الزورب باللمعان؟").json()
    assert body["abstained"] is True
