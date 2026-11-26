"""Summary modes, explanation depth and quiz types. Plain instruction text added to the model prompt; the grounding gates are unchanged."""
from __future__ import annotations

SUMMARY_MODES: dict[str, str] = {
    "quick": "ملخص مراجعة سريعة: 5 إلى 8 نقاط قصيرة جدا.",
    "detailed": "ملخص مفصل: اشرح كل فكرة رئيسية في فقرة قصيرة بالترتيب.",
    "exam": "ملخص للامتحان: ركز على اللي بييجي كتير في الامتحان من المقاطع (تعريفات، أسباب، مقارنات) في نقاط.",
    "definitions": "قائمة تعريفات: كل مصطلح مهم وتعريفه في جملة، من المقاطع بس.",
}
DEPTHS: dict[str, str] = {
    "beginner": "المستوى مبتدئ: لغة بسيطة وتشبيه قصير لو المقاطع تسمح، وبدون مصطلحات غير مشروحة.",
    "normal": "",
    "advanced": "المستوى متقدم: تفاصيل الآلية والمصطلحات الدقيقة كما وردت في المقاطع.",
}
QUIZ_TYPES = ("mcq", "tf", "case")
DIFFICULTIES = ("foundation", "application", "challenge")
MAX_QUIZ_COUNT = 5
TF_OPTIONS = ["صح", "غلط"]


def quiz_type_text(qtype: str) -> str:
    if qtype == "tf":
        return 'اعمل جملة صح/غلط واحدة. options لازم تكون بالظبط ["صح","غلط"] وanswer_idx هو 0 لو الجملة صحيحة و1 لو غلط.'
    if qtype == "case":
        return "اعمل سؤال حالة: ابدأ بحالة قصيرة من المقاطع (سطرين) وبعدين السؤال، و4 اختيارات مختلفة، واحد صح بس."
    return "اعمل سؤال اختيار من متعدد واحد، 4 اختيارات مختلفة، واحد صح بس."
