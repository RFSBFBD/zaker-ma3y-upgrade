# Throwaway diagnostic probe, NOT committed: needs env OPENROUTER_API_KEY. Calls the real API.
# Question: when a real call abstains with unsupported_or_invalid, what did the model actually return?
import os, uuid
from sqlalchemy import select
from app.models import ChatMessage
from app.orchestration.agent import run_goal
from app.orchestration.provider import OpenRouterProvider
from conftest import LECTURE, make_user
from test_agent import mk_lecture

EN = ("Warfarin inhibits vitamin K epoxide reductase, which reduces the synthesis of clotting factors II, VII, IX and X. "
      "The usual target INR for most patients is 2.5. Heparin acts through antithrombin and works within minutes, so it "
      "is used when a fast anticoagulant effect is needed.")
QS = [(EN, "إزاي بيشتغل الهيبارين؟"), (EN, "إيه هدف الـ INR في معظم المرضى؟"), (EN, "How does heparin work?"),
      (EN, "What is the usual target INR?"), (LECTURE, "إزاي الزورب بيتحسب؟"), (LECTURE, "الاختبار الأخير بيتم إزاي؟"),
      (LECTURE, "How is zorb calculated?"), (LECTURE, "How often does the blue device record?")]


class Rec:
    """Records every raw model output so a failed generation can be read, not guessed."""
    def __init__(self, inner): self.inner, self.rows = inner, []
    def __getattr__(self, k): return getattr(self.inner, k)
    def estimate_cost(self, *a, **k): return self.inner.estimate_cost(*a, **k)
    def generate(self, system, prompt, json_mode=False):
        r = self.inner.generate(system, prompt, json_mode=json_mode)
        self.rows.append(r.text)
        return r


def test_abstain_probe(db):
    rounds = int(os.environ.get("PROBE_ROUNDS", "4"))
    key = os.environ.get("OPENROUTER_API_KEY", "")
    assert key
    u = make_user(db, phone="01012397777")
    lecs = {}
    for t in (EN, LECTURE):
        lec = mk_lecture(db, u, t); lec.status = "ready"; db.commit(); lecs[t] = lec
    rec = Rec(OpenRouterProvider(key, [os.environ.get("PROBE_MODEL", "openai/gpt-oss-120b")]))
    bad = 0
    for rnd in range(1, rounds + 1):
        for text, q in QS:
            n0 = len(rec.rows)
            run = run_goal(db, rec, u, "answer", f"ab-{uuid.uuid4()}", lecs[text].id, {"question": q, "intent": "ask", "lang": None})
            outs = rec.rows[n0:]
            tag = "OK " if run.status == "done" else "!! "
            if run.status != "done":
                bad += 1
            print("%s r%d %-34s %-9s err=%-24s calls=%d" % (tag, rnd, q[:34], run.status, run.error or "-", len(outs)))
            for i, o in enumerate(outs):
                print("      call%d len=%-4d %s" % (i, len(o), (o or "<EMPTY>").replace("\n", " ")[:240]))
    print("\nABSTAIN PROBE: %d of %d runs not done" % (bad, len(rows)))
