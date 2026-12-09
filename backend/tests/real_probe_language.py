# Manual probe, NOT part of the suite: needs env OPENROUTER_API_KEY. Calls the real API. Never commit a key.
# Runs the app's own answer chain (run_goal -> generate_answer -> verify -> judge) with NO lang pick, exactly like the
# page's default "same as the lecture", and asks: does the answer come back in the language of the question?
# Run: pytest tests/real_probe_language.py::test_language_probe -q -s
import os
import uuid

from sqlalchemy import select

from app.models import ChatMessage
from app.orchestration.agent import run_goal
from app.orchestration.provider import OpenRouterProvider
from app.learning.xcheck import prose_script
from conftest import LECTURE
from test_agent import mk_lecture
from conftest import make_user

EN = ("Warfarin inhibits vitamin K epoxide reductase, which reduces the synthesis of clotting factors II, VII, IX and X. "
      "The usual target INR for most patients is 2.5. Heparin acts through antithrombin and works within minutes, so it "
      "is used when a fast anticoagulant effect is needed.")

# (expected script, lecture text, question)
CASES = [
    ("ar", EN, "إزاي بيشتغل الهيبارين؟"),
    ("ar", EN, "إيه هدف الـ INR في معظم المرضى؟"),
    ("lat", EN, "How does heparin work?"),
    ("lat", EN, "What is the usual target INR?"),
    ("ar", LECTURE, "إزاي الزورب بيتحسب؟"),
    ("ar", LECTURE, "الاختبار الأخير بيتم إزاي؟"),
    ("lat", LECTURE, "How is zorb calculated?"),
    ("lat", LECTURE, "How often does the blue device record?"),
]


def test_language_probe(db):
    key = os.environ.get("OPENROUTER_API_KEY", "")
    assert key, "set OPENROUTER_API_KEY"
    u = make_user(db, phone="01012397777")
    lecs = {}
    for text in (EN, LECTURE):
        lec = mk_lecture(db, u, text)
        lec.status = "ready"
        db.commit()
        lecs[text] = lec
    p = OpenRouterProvider(key, ["openai/gpt-oss-120b"])
    rows = []
    for want, text, q in CASES:
        run = run_goal(db, p, u, "answer", f"lang-{uuid.uuid4()}", lecs[text].id, {"question": q, "intent": "ask", "lang": None})
        m = db.scalars(select(ChatMessage).where(ChatMessage.role == "assistant").order_by(ChatMessage.id.desc())).first()
        got = prose_script(m.content) if m else "none"
        rows.append((want, got, run.status, (m.content if m else "").replace("\n", " ")[:80]))
        print("  LANG want=%-3s got=%-4s %-9s err=%-28s %s" % (*rows[-1][:3], run.error or "-", rows[-1][3]))
    answered = [r for r in rows if r[2] == "done"]
    bad = [r for r in answered if r[0] != r[1]]
    print("\nLANG PROBE: %d questions, %d answered, %d in the wrong language, %d abstained"
          % (len(rows), len(answered), len(bad), len(rows) - len(answered)))
    assert not bad, "%d of %d answers came back in the wrong language" % (len(bad), len(answered))
