# Manual probe, NOT part of the suite: needs env K=<Gemini key>. Calls the real API with a fictional lecture. Never commit a key.
import os, json, uuid
from sqlalchemy import select
from app.models import AgentStep
from app.orchestration.study import segment_transcript
from app.orchestration.agent import run_goal
from app.orchestration.provider import GeminiProvider
from test_agent import mk_lecture
from conftest import make_user

NODES = ['تكوين البول', 'تنظيم هرموني', 'وظائف إضافية', 'الترشيح (الكبيبة)', 'إعادة الامتصاص', 'الألدوستيرون و ADH']

import app.orchestration.agent as ag
_orig=ag.parse_quiz
def _pq(raw,allowed,n=4):
    r=_orig(raw,allowed,n)
    if r is None: 
        import json as J
        try:
            from app.orchestration.study import QuizOut,_loads,_cites
            o=_loads(raw);o['cites']=[n for n in _cites(o.get('cites'),10000) if n in {x.n for x in allowed}];QuizOut.model_validate(o);print('BADQUIZ opts',len(o['options']),len(set(map(str.strip,o['options']))),'ans',o['answer_idx'],'cites',o['cites'],[len(x) for x in o['options']])
        except Exception as e: print('BADQUIZ',str(e)[:300].replace(chr(10),' '))
    return r
ag.parse_quiz=_pq

def test_probe(db):
    u = make_user(db)
    lec = mk_lecture(db, u, open('/tmp/lec_real.txt').read())
    lec.pack = {"summary": [], "explanation": [], "brainstorm": [], "dropped": 0,
                "map": {"root": "وظائف الكلى", "nodes": [{"id": str(i), "label": n, "parent": "root"} for i, n in enumerate(NODES)]}}
    lec.status = "ready"; db.commit()
    p = GeminiProvider(os.environ["K"], "gemini-3.1-flash-lite")
    from app.models import ChatMessage
    for goal,ex in [("answer",{"question":"ما هي القيمة الطبيعية لمعدل الترشيح الكبيبي؟","intent":"ask","lang":None}),("answer",{"question":"اشرح لي دور الألدوستيرون","intent":"explain","lang":None}),("external",{"question":"ما هي عاصمة فرنسا؟"})]:
        run = run_goal(db, p, u, goal, f"{goal}-{uuid.uuid4()}", lec.id, ex)
        m=db.scalars(select(ChatMessage).where(ChatMessage.role=="assistant").order_by(ChatMessage.id.desc())).first()
        print("PROBE",goal,ex["question"][:30],run.status,run.error,"|",(m.content if m else "")[:230].replace(chr(10)," "))
