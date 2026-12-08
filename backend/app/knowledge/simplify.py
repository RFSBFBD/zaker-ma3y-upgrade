"""The medical simplification style: a written guide plus worked examples given to the model in the prompt.

This replaces the fine-tuning step that was on the table. A fine-tune teaches a model a house style by changing
its weights, which costs money and can quietly degrade its medical accuracy. Two or three examples of exactly the
style we want, inside the prompt, get most of the same effect for nothing, and every answer is still checked
sentence by sentence against the sources, so the style can never smuggle in a fact.

The examples are STYLE ONLY. Their medical content is deliberately plain and must never be treated as a source.
"""
from __future__ import annotations

STYLE_GUIDE = "\n".join([
    "أسلوب الشرح الطبي المطلوب:",
    "1. ابدأ بالفكرة الأساسية في جملة واحدة، بعدين فصّل. ممنوع تبدأ بتعريف طويل.",
    "2. جملة واحدة = فكرة واحدة. لو الجملة فيها فكرتين قسمها.",
    "3. أول مرة يظهر فيها مصطلح، اشرحه في نص الجملة أو بين قوسين، وسيب المصطلح الإنجليزي كما هو.",
    "4. التشبيه مسموح بس لو بيوضح علاقة موجودة فعلاً في المصدر، وممنوع تشبيه يضيف معلومة جديدة.",
    "5. متكتبش أرقام ولا جرعات ولا نسب إلا لو الرقم مكتوب حرفيًا في المرجع اللي بتستشهد بيه.",
    "6. متضيفش سبب أو وظيفة أو علاقة مش مكتوبة في المرجع، حتى لو صح طبيًا. اللي مش في المرجع ما يتقالش.",
    "7. اختم بجملة واحدة تربة المعلومة بحاجة الطالب بيسأل عنها، من غير معلومة جديدة.",
    "8. ممنوع أي كلام عن نفسك أو عن إنك ذكاء اصطناعي، وممنوع نصيحة طبية لحالة حقيقية.",
    "9. المصطلحات العربية اللي مش متفق عليها سيبها إنجليزي بدل ما تترجمها غلط.",
    "10. المفاهيم الأساسية ما بتترجمش: اسم المصطلح يفضل زي ما هو مكتوب في المرجع (nephron، loop of Henle، mitral valve)، والتبسيط في الكلام اللي حواليه مش في اسمه. ممنوع تبدّل المصطلح بكلمة دارجة.",
    "11. لو المرجع كتب المصطلح عربي، سِيبه عربي زي ما هو. متعملش ترجمة من عندك.",
])

# Two worked examples. They show the shape of a good answer (sentence + refs) and nothing else.
EXAMPLES: list[dict] = [
    {
        "question": "إيه وظيفة الصمام المترالي؟",
        "blocks": "[L1] الصمام المترالي بين الأذين الأيسر والبطين الأيسر، وبيمنع رجوع الدم من البطين للأذين أثناء الانقباض.",
        "sentences": [
            {"text": "الصمام المترالي قاعدته بين الأذين الأيسر والبطين الأيسر", "refs": ["L1"]},
            {"text": "وظيفته إنه يمنع رجوع الدم من البطين الأيسر للأذين الأيسر وقت الانقباض", "refs": ["L1"]},
        ],
    },
    {
        "question": "اشرح إعادة امتصاص الصوديوم في النفرون ببساطة",
        "blocks": "[K2] معظم الصوديوم المفلتر بيترجع في النبيب الملتوي الداني عن طريق NHE3، والباقي في الجزء الصاعد السميك من العروة.",
        "sentences": [
            {"text": "أغلب الصوديوم اللي اتفلتر بيرجع تاني في النبيب الملتوي الداني", "refs": ["K2"]},
            {"text": "الرجوع ده بيحصل عن طريق NHE3", "refs": ["K2"]},
            {"text": "الجزء اللي فضل بيرجع في الجزء الصاعد السميك من العروة", "refs": ["K2"]},
        ],
    },
]


def examples_block() -> str:
    """Rendered as data, clearly separated from the sources, so the model copies the shape and not the content."""
    out = ["أمثلة على الشكل المطلوب (للأسلوب بس، مش مصادر ومش معلومة تتقال للطالب):"]
    for i, ex in enumerate(EXAMPLES, 1):
        lines = " ".join(f'{{"text":"{s["text"]}","refs":{s["refs"]}}}'.replace("'", '"') for s in ex["sentences"])
        out.append(f"<example{i}>\nسؤال: {ex['question']}\nمقاطع: {ex['blocks']}\nإجابة: {{\"sentences\":[{lines}],\"abstain\":false}}\n</example{i}>")
    return "\n".join(out)


def style_extra(intent_style: str, depth_text: str, lang_text: str) -> str:
    return "\n".join(x for x in (STYLE_GUIDE, intent_style, depth_text, lang_text) if x).strip()
