import os
import json, math, re, httpx, collections
from app.orchestration.study import segment_transcript, retrieve
K=open(os.environ["CF_TOKEN_FILE"]).read().strip()
A=os.environ["CF_ACCOUNT_ID"]
def emb(texts):
    out=[]
    for i in range(0,len(texts),20):
        r=httpx.post(f"https://api.cloudflare.com/client/v4/accounts/{A}/ai/run/@cf/baai/bge-m3",headers={"Authorization":f"Bearer {K}"},json={"text":texts[i:i+20]},timeout=60)
        j=r.json(); assert j.get("success"),j; out+=j["result"]["data"]
    return out
cos=lambda a,b: sum(x*y for x,y in zip(a,b))/(math.sqrt(sum(x*x for x in a))*math.sqrt(sum(y*y for y in b)))
D=os.path.dirname(os.path.abspath(__file__))+"/"; lec={n:segment_transcript(open(D+n+".txt").read()) for n in ("lec1","lec2","lec3")}
E={n:emb([s.text for s in segs]) for n,segs in lec.items()}
Q=json.load(open(D+"qs.json")); QE=emb([q[1] for q in Q])
norm=lambda t: re.sub("[\u064B-\u0652]","",t)
def rrf(lists,k=60):
    sc=collections.Counter()
    for L in lists:
        for r,n in enumerate(L): sc[n]+=1/(k+r+1)
    return [n for n,_ in sc.most_common()]
res=collections.Counter(); miss=collections.defaultdict(list)
for i,(l,q,must) in enumerate(Q):
    segs=lec[l]; byn={s.n:s for s in segs}
    L=[s.n for s in retrieve(segs,q,len(segs))]
    em=[segs[j].n for j in sorted(range(len(segs)),key=lambda j:-cos(QE[i],E[l][j]))]
    orders={"lexical":L,"embedding":em,"hybrid":rrf([L,em])}
    for name,o in orders.items():
        for k in (1,3,5):
            ok=all(norm(m) in norm(" ".join(byn[n].text for n in o[:k])) for m in must)
            res[(name,k)]+=ok
            if not ok and k==3: miss[name].append(q)
print(len(Q),"questions")
for k in (1,3,5): print("top",k,{n:res[(n,k)] for n in ("lexical","embedding","hybrid")})
for n,v in miss.items(): print(n,"missed@3:",v)
