"""Explanation language choice. Independent of the lecture's own language and of the UI language.
The choice only changes the instruction sent with an answer/explain call; it never changes stored lecture text."""
from __future__ import annotations

LANGS = {"en", "ar", "egy"}

PRESERVE = ("سيب كما هي بالإنجليزي من غير ترجمة: المصطلحات الطبية والاختصارات وأسماء الأدوية والجينات والأمراض والأشخاص والمراجع "
            "والجمل المقتبسة من المحاضرة. ممكن تحط ترجمة قصيرة بين قوسين بعد المصطلح أول مرة بس، ومتغيّرش الأصل.")

TEXT = {
    "en": "اكتب الشرح كله بالإنجليزي البسيط. " + PRESERVE.replace("بالإنجليزي", "بلغتها الأصلية"),
    "ar": "اكتب الشرح بالعربي الفصحى المبسطة. " + PRESERVE,
    "egy": "اكتب الشرح بالعامية المصرية. " + PRESERVE,
}


def clean(v: str | None) -> str:
    return v if v in LANGS else ""


def instruction(v: str | None) -> str:
    return TEXT.get(v or "", "")
