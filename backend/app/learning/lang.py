"""Explanation language choice. Independent of the lecture's own language and of the UI language.
The choice only changes the instruction sent with an answer/explain call; it never changes stored lecture text."""
from __future__ import annotations

import re

LANGS = {"en", "ar", "egy"}
_AR = re.compile(r"[\u0600-\u06FF]")
_LAT = re.compile(r"[A-Za-z]")

# Whole-lecture output (a summary) follows the lecture's own language; a question follows the student's words.
LECTURE_WIDE = {"summarize"}

PRESERVE = ("سيب كما هي بالإنجليزي من غير ترجمة: المصطلحات الطبية والاختصارات وأسماء الأدوية والجينات والأمراض والأشخاص والمراجع "
            "والجمل المقتبسة من المحاضرة. ممكن تحط ترجمة قصيرة بين قوسين بعد المصطلح أول مرة بس، ومتغيّرش الأصل.")

TEXT = {
    "en": "اكتب الشرح كله بالإنجليزي البسيط. " + PRESERVE.replace("بالإنجليزي", "بلغتها الأصلية"),
    "ar": "اكتب الشرح بالعربي الفصحى المبسطة. " + PRESERVE,
    "egy": "اكتب الشرح بالعامية المصرية. " + PRESERVE,
}


def clean(v: str | None) -> str:
    return v if v in LANGS else ""


def of_text(text: str | None) -> str:
    """Language of a piece of text by its letters: Arabic script -> "ar", Latin -> "en", nothing -> "". No model call."""
    t = text or ""
    ar, lat = len(_AR.findall(t)), len(_LAT.findall(t))
    if not ar and not lat:
        return ""
    return "ar" if ar >= lat else "en"


def resolve(choice: str | None, question: str = "", lecture: str = "", intent: str = "") -> str:
    """Pin the explanation language so the model never chooses it: the student's own pick wins, and with none the answer
    follows the question they wrote (or, for a whole-lecture summary, the lecture itself). Never returns ""."""
    picked = clean(choice)
    if picked:
        return picked
    if intent in LECTURE_WIDE:
        return of_text(lecture) or of_text(question) or "ar"
    return of_text(question) or of_text(lecture) or "ar"


def instruction(v: str | None) -> str:
    return TEXT.get(v or "", "")
