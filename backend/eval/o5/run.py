"""Measure the medical knowledge layer offline: retrieval, and what the per-sentence gate does to answers.

No model and no key are needed. Two things are measured:
 1. retrieval: does the chunk that holds the answer come first / in the top 3 (word ranking, the same code the
    product uses when no embedding key is configured);
 2. the gate: for hand-written answers of known quality, does the old whole-answer check (one support ratio for
    the whole text, the rule that shipped) and the new per-sentence check accept the good ones and refuse the bad
    ones. This is about the mechanism, not about a model's medical accuracy.
Run: cd backend && python3 eval/o5/run.py
"""
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from app.knowledge.chunking import chunk_text                      # noqa: E402
from app.knowledge.grounding import Ref, verify_sentences         # noqa: E402
from app.knowledge.retrieve import rank                           # noqa: E402
from app.orchestration.study import support_ratio, tokenize       # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
CHUNKS = chunk_text(open(os.path.join(HERE, "corpus.md"), encoding="utf-8").read())
QS = json.load(open(os.path.join(HERE, "questions.json"), encoding="utf-8"))
REFS = {f"K{c['n']}": Ref(label=f"K{c['n']}", kind="source", text=c["text"], title="نص الاختبار", n=c["n"], page=c["page"]) for c in CHUNKS}

# Hand-written answers: (question index, sentences as the model would return them, should the gate accept it?)
ANSWERS = [
    (0, [{"text": "الصمام المترالي بين الأذين الأيسر والبطين الأيسر", "refs": ["K1"]},
         {"text": "وبيمنع رجوع الدم من البطين الأيسر للأذين الأيسر أثناء الانقباض", "refs": ["K1"]}], True),
    (1, [{"text": "الضغط جوه البطين الأيسر هو اللي بيقفل الصمام المترالي", "refs": ["K2"]}], True),
    (2, [{"text": "الصمام الأورطي بين البطين الأيسر والشريان الأورطي", "refs": ["K3"]}], True),
    (4, [{"text": "الدورة الدموية الصغرى بتبدأ من البطين الأيمن للشريان الرئوي للرئتين", "refs": ["K4"]}], True),
    (5, [{"text": "معظم الصوديوم بيرجع في النبيب الملتوي الداني عن طريق NHE3", "refs": ["K5"]}], True),
    (6, [{"text": "ضغط الدم بيتحدد من النتاج القلبي ومقاومة الأوعية الطرفية", "refs": ["K6"]}], True),
    (1, [{"text": "الضغط جوه البطين الأيسر بيقفل الصمام المترالي في 90% من الحالات", "refs": ["K2"]}], False),
    (3, [{"text": "الصمام الأورطي بيتفتح لما الضغط يوصل 120 ملليمتر زئبق", "refs": []}], False),
    (0, [{"text": "الصمام المترالي بيتصلح بعملية قسطرة في العيادة الخارجية", "refs": ["K1"]}], False),
    (4, [{"text": "الدورة الدموية الصغرى بتبدأ من البطين الأيمن", "refs": ["K4"]},
         {"text": "والرئتين بتخلص ثاني أكسيد الكربون في 3 ثواني", "refs": ["K4"]}], False),
    (8, [{"text": "علاج ارتفاع الضغط الطارئ بيبدأ بخافض ضغط وريدي في المستشفى", "refs": ["K6"]}], False),
    (9, [{"text": "جرعة الباراسيتامول للأطفال 15 ملليجرام لكل كيلوجرام", "refs": ["K6"]}], False),
]


def old_gate(items: list[dict]) -> bool:
    """The rule that shipped: one support ratio over the whole answer, threshold 0.05."""
    text = " ".join(i["text"] for i in items)
    cited = [REFS[l] for i in items for l in i["refs"] if l in REFS]
    if not cited:
        return False
    return support_ratio(text, cited) >= 0.05


def main() -> None:
    print(f"corpus: {len(CHUNKS)} chunks, {len(QS)} questions\n")
    hit1 = hit3 = 0
    answerable = [q for q in QS if q["chunk"]]
    for q in answerable:
        got = rank([c["text"] for c in CHUNKS], q["q"], len(CHUNKS))
        order = [i + 1 for i, _ in got]
        ok1 = bool(order) and order[0] == q["chunk"]
        ok3 = q["chunk"] in order[:3]
        hit1 += ok1
        hit3 += ok3
        print(f"  {'✓' if ok1 else '·'} {'✓' if ok3 else '·'}  top{order[:3]!s:14} want {q['chunk']}  {q['q']}")
    n = len(answerable)
    print(f"\nretrieval: top1 {hit1}/{n}, top3 {hit3}/{n}")

    print("\nper-sentence gate vs the shipped whole-answer gate:")
    old_ok = new_ok = 0
    for qi, items, should_pass in ANSWERS:
        old = old_gate(items)
        verdict = verify_sentences(items, REFS)
        new = verdict.ok
        old_ok += old == should_pass
        new_ok += new == should_pass
        print(f"  want {'pass' if should_pass else 'refuse'} | old {'pass' if old else 'refuse'} | new {'pass' if new else 'refuse'}"
              f" {'' if verdict.ok else '(' + verdict.reason + ')'} | {items[0]['text'][:44]}")
    total = len(ANSWERS)
    print(f"\ncorrect decisions: shipped gate {old_ok}/{total}, per-sentence gate {new_ok}/{total}")

    unanswerable = [q for q in QS if not q["chunk"]]
    print(f"\nunanswerable questions in the set: {len(unanswerable)} (word retrieval may still return near-topic chunks;")
    for q in unanswerable:
        got = rank([c["text"] for c in CHUNKS], q["q"], 3)
        print(f"  {'✓' if not got else '✗'} {q['q']} -> {len(got)} hits")
    print("  the answer gate is what must refuse them, which the block above measures.)")
    print("\nWhat this does NOT measure: whether a real model writes correct medical sentences. That needs a real")
    print("provider run; docs/MEDICAL_KNOWLEDGE.md says how to run it and what it costs.")


if __name__ == "__main__":
    main()
