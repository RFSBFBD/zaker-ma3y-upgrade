"""Rule-based intent routing for student questions. Deterministic and testable; it is NOT a learned classifier.
The intent only changes the style instruction given to the model and, for 'quiz_me', skips the model entirely.
Anything that matches no rule is 'ask' (plain grounded answer)."""
from __future__ import annotations
import re

_DIACRITICS = re.compile("[\u064b-\u065f\u0670\u0640]")


def norm(t: str) -> str:
    t = _DIACRITICS.sub("", t.lower())
    return t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا").replace("ى", "ي").replace("ة", "ه")


# Order matters: the first rule that matches wins.
RULES: list[tuple[str, tuple[str, ...]]] = [
    ("quiz_me", ("اختبرني", "تختبرني", "اختبر معلوماتي", "اسالني", "quiz me", "test me", "امتحني")),
    ("memorize", ("احفظ", "حفظ", "mnemonic", "حيله للحفظ", "اتذكر", "افتكر ازاي", "اراجع بسرعه")),
    ("compare", ("الفرق بين", "فرق بين", "قارن", "compare", "difference between", " vs ")),
    ("simplify", ("بسط", "ببساطه", "مش فاهم", "مفهمتش", "فهمني", "simple", "eli5", "بطريقه سهله")),
    ("example", ("مثال", "امثله", "example", "حاله", "case")),
    ("clinical", ("اكلينيك", "كلينيك", "مريض", "تشخيص", "علاج", "clinical", "patient", "تطبيق عملي")),
    ("summarize", ("لخص", "ملخص", "summar", "الخلاصه", "اهم النقاط")),
    ("explain", ("اشرح", "وضح", "فسر", "ليه", "لماذا", "ازاي", "explain", "why ", "how does", "how do")),
    ("define", ("يعني ايه", "ما هو", "ما هي", "تعريف", "define", "what is", "ايه هو", "ايه هي")),
]

STYLE: dict[str, str] = {
    "quiz_me": "",
    "memorize": "الطالب عايز يحفظ: اديه الأساسيات في نقاط قصيرة وحيلة تذكّر لو في نص يدعمها، من المقاطع بس.",
    "compare": "الطالب عايز مقارنة: اعرض الفرق نقطة نقطة بوضوح، من المقاطع بس.",
    "simplify": "الطالب مش فاهم: اشرح ببساطة وبخطوات قصيرة من غير مصطلحات زيادة، من المقاطع بس.",
    "example": "الطالب عايز مثال: اعرض مثال من المقاطع بس، ولو مفيش مثال فيها قول كده ومتألفش.",
    "clinical": "الطالب مهتم بالتطبيق: اربط الإجابة بالمقاطع بس، ومتديش نصيحة طبية لحالة حقيقية.",
    "summarize": "الطالب عايز تلخيص: لخّص المقاطع المناسبة في نقاط قصيرة.",
    "explain": "الطالب عايز شرح: اشرح السبب والآلية بالتفصيل المناسب لمستواه، من المقاطع بس.",
    "define": "الطالب عايز تعريف: ابدأ بتعريف مباشر في جملة، وبعدين تفصيل قصير، من المقاطع بس.",
    "ask": "",
}

LABELS: dict[str, str] = {
    "quiz_me": "اختبار", "memorize": "حفظ", "compare": "مقارنة", "simplify": "تبسيط", "example": "مثال",
    "clinical": "تطبيق", "summarize": "تلخيص", "explain": "شرح", "define": "تعريف", "ask": "سؤال",
}


def classify(question: str) -> str:
    q = " " + norm(question) + " "
    for intent, keys in RULES:
        if any(norm(k) in q for k in keys):
            return intent
    return "ask"
