"""The explanation language is pinned by the app, never left to the model.

Before this, an empty `lang` (the page's default "same as the lecture") produced no instruction at all, so the same
Arabic question answered in Arabic one time and in English the next, depending on how the lecture text pulled the model.
"""
from __future__ import annotations
import json
import pytest

from app.learning import lang
from conftest import FakeProvider, LECTURE, make_user
from test_agent import mk_lecture
from test_library import login

EN = ("Warfarin inhibits vitamin K epoxide reductase, which reduces the synthesis of clotting factors II, VII, IX and X. "
      "The usual target INR for most patients is 2.5.")
ANS_AR = {"answer": "الزورب بيتحسب من عدد اللمعان في الثانية", "cites": [1], "supported": True}
ANS_EN = {"answer": "The usual target INR for most patients is 2.5.", "cites": [1], "supported": True}
AR_ASK = "اكتب الشرح بالعربي الفصحى"
EN_ASK = "اكتب الشرح كله بالإنجليزي البسيط"


class Spy(FakeProvider):
    def generate(self, system, prompt, **kw):
        self.prompts = getattr(self, "prompts", []) + [prompt]
        return super().generate(system, prompt, **kw)


def test_of_text_reads_the_letters():
    assert lang.of_text("إيه هدف الـ INR في معظم المرضى؟") == "ar"      # Arabic words with an English term stay Arabic
    assert lang.of_text("What is the usual target INR?") == "en"
    assert lang.of_text("") == "" and lang.of_text(None) == ""


@pytest.mark.parametrize("choice,question,lecture,intent,want", [
    ("ar", "What is the target INR?", "", "ask", "ar"),          # the student's pick always wins
    ("egy", "What is the target INR?", "", "ask", "egy"),
    (None, "إزاي بيشتغل الهيبارين؟", EN, "ask", "ar"),             # Arabic question over an English lecture -> Arabic
    ("", "How does heparin work?", LECTURE, "ask", "en"),        # English question over an Arabic lecture -> English
    (None, "لخص المحاضرة: X", EN, "summarize", "en"),             # a whole-lecture summary follows the lecture
    (None, "لخص المحاضرة: X", LECTURE, "summarize", "ar"),
    ("xx", "إيه الـ INR؟", "", "ask", "ar"),                       # an unknown value is ignored, not passed on
    (None, "", "", "ask", "ar"),                                  # nothing to go on: still pinned
])
def test_resolve_never_leaves_the_language_to_the_model(choice, question, lecture, intent, want):
    got = lang.resolve(choice, question, lecture, intent)
    assert got == want and got in lang.LANGS


def test_an_arabic_question_gets_the_arabic_instruction_without_a_pick(db, monkeypatch):
    u = make_user(db, phone="01280000021"); lec = mk_lecture(db, u, LECTURE); lec.status = "ready"; db.commit()
    p = Spy(json.dumps(ANS_AR, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280000021")
    r = c.post(f"/api/lectures/{lec.id}/ask", json={"question": "إزاي الزورب بيتحسب؟", "request_id": "lg1"}, headers=h)
    assert r.status_code == 200, r.text
    assert AR_ASK in p.prompts[0] and EN_ASK not in p.prompts[0]


def test_an_english_question_gets_the_english_instruction_without_a_pick(db, monkeypatch):
    u = make_user(db, phone="01280000022"); lec = mk_lecture(db, u, EN); lec.status = "ready"; db.commit()
    p = Spy(json.dumps(ANS_EN, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280000022")
    r = c.post(f"/api/lectures/{lec.id}/ask", json={"question": "What is the usual target INR?", "request_id": "lg2"}, headers=h)
    assert r.status_code == 200, r.text
    assert EN_ASK in p.prompts[0] and AR_ASK not in p.prompts[0]


def test_a_summary_without_a_pick_follows_the_lecture(db, monkeypatch):
    u = make_user(db, phone="01280000023"); lec = mk_lecture(db, u, EN); lec.status = "ready"; db.commit()
    p = Spy(json.dumps(ANS_EN, ensure_ascii=False)); monkeypatch.setattr("app.api.student.get_provider", lambda: p)
    c, h = login("01280000023")
    r = c.post(f"/api/lectures/{lec.id}/summary", json={"mode": "quick", "depth": "normal", "request_id": "lg3"}, headers=h)
    assert r.status_code == 200, r.text
    assert EN_ASK in p.prompts[0]
