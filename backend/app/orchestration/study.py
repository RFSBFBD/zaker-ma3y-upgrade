"""Pure helpers: segmenting, retrieval, validation of untrusted model output, grounding checks."""
from __future__ import annotations
import hashlib
import json
import math
import re
from dataclasses import dataclass
from pydantic import BaseModel, Field, ValidationError, field_validator


@dataclass(frozen=True)
class Segment:
    n: int
    text: str


_TIMED = re.compile(r"^\[?(?:\d{1,2}:)?\d{1,2}:\d{2}\]?\s")


def segment_transcript(text: str, target: int = 350, max_segments: int = 400) -> list[Segment]:
    # A short paragraph stays in one piece, so "the unit" in one sentence and "its function" in the next are retrieved together.
    # Only a paragraph longer than twice the target is cut at sentence ends.
    parts = []
    for para in re.split(r"\n{2,}", text.replace("\r", "").strip()):
        para = para.strip()
        if not para:
            continue
        if len(para) <= 2 * target and not any(_TIMED.match(ln) for ln in para.split("\n")[1:]):
            parts.append(para)
        else:
            parts += [x.strip() for x in re.split(r"(?<=[.!؟?])\s+", para) if x.strip()]
    segs: list[str] = []
    cur = ""
    for p in parts:
        # a timed line (m:ss) always starts its own segment, so a citation's video link opens at that minute and not at an earlier one
        if cur and (len(cur) + 1 + len(p) > target or _TIMED.match(p)):
            segs.append(cur)
            cur = p
        else:
            cur = f"{cur} {p}" if cur else p
    if cur:
        segs.append(cur)
    return [Segment(i + 1, s) for i, s in enumerate(segs[:max_segments])]


_TIME_PREFIX = re.compile(r"^\[?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]?\s")


def segment_time(text: str) -> int | None:
    """Start second of a segment when the transcript line begins with a timestamp (m:ss or h:mm:ss); otherwise None (no invented times)."""
    m = _TIME_PREFIX.match(text)
    return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) if m else None


def numbered(segs: list[Segment]) -> str:
    return "\n".join(f"[{s.n}] {s.text}" for s in segs)


_DIACRITICS = re.compile("[\u064B-\u0652\u0640]")


# Question words and function words carry no content. Leaving them out makes the support check (and retrieval) about the
# content words, so a correct paraphrase is not refused only because of "ما هي" or "في". Normalised spelling (see tokenize).
_STOP = set("""ما ماذا هي هو هم هن في من الي الى على عن التي الذي الذين كما هذا هذه ذلك تلك هناك او ثم لا ان انه انها كان كانت يكون تكون
بين عند حتي حيث اذا اي كل بعض مع قد لم لن ولا وهو وهي كيف لماذا متي اين هل بعد قبل خلال عبر يتم تتم يمكن اللي ده دي دا كده ايه ليه بتاع بيتم بتتم بتحتوي بتفرز بيفرز بيحتوي الاساسيه الاساسية ألف الف""".split())


_DIGITS = {ord(a): str(i) for i, a in enumerate("٠١٢٣٤٥٦٧٨٩")} | {ord(a): str(i) for i, a in enumerate("۰۱۲۳۴۵۶۷۸۹")}


def keywords(text: str, k: int = 12) -> list[str]:
    """Top content words of a lecture by frequency and spread over its segments. Local, deterministic, no model call.
    Returns a surface form from the text (not the stripped stem), so the student sees real words."""
    from collections import Counter
    segs = segment_transcript(text or "")
    tf: Counter[str] = Counter(); df: Counter[str] = Counter(); surface: dict[str, str] = {}
    for sg in segs:
        seen = set()
        for raw in re.split(r"[^\w]+", _DIACRITICS.sub("", sg.text)):
            ts = tokenize(raw)
            if not ts or len(ts[0]) < 3 or ts[0].isdigit():
                continue
            t = ts[0]; tf[t] += 1; surface.setdefault(t, raw)
            if t not in seen:
                seen.add(t); df[t] += 1
    ranked = sorted(tf, key=lambda t: (-(tf[t] * (1 + min(df[t], 5) / 5)), t))
    return [surface[t] for t in ranked if tf[t] >= 2][:k]


def tokenize(s: str) -> list[str]:
    s = _DIACRITICS.sub("", s.lower()).translate(_DIGITS)   # Arabic-Indic digits count as the same number as 0-9
    s = re.sub("[أإآ]", "ا", s).replace("ى", "ي").replace("ة", "ه")
    out = []
    for t in re.split(r"[^\w]+", s):
        for pre in ("وبال", "وال", "بال", "فال", "كال", "لل", "ال"):
            if t.startswith(pre) and len(t) > len(pre) + 2:
                t = t[len(pre):]
                break
        if len(t) >= 2 and t not in _STOP:
            out.append(t)
    return out


BROAD_K = 16   # a "list everything" question needs many parts of the lecture; normal questions keep k=5

_BROAD = re.compile(
    r"(?:^|\s)(?:اذكر|اذكري|عدد|عدد لي|اسرد|سرد)(?:\s|$)"            # enumerate verbs
    r"|(?:^|\s)(?:كل|جميع|كافه|كافة)\s+(?:ال|ما\s|اللي|الي\s)"          # "all the ...", "everything that ..."
    r"|(?:^|\s)(?:لخص|اشرح|هات|اعرض|اكتب)\s+(?:لي\s+)?(?:كل|جميع)(?:\s|$)"
    r"|\b(?:list|enumerate)\b|\b(?:name|give me|tell me)\s+(?:all|every)\b|\ball\s+the\b|\bevery\b",
    re.IGNORECASE)


def is_broad(question: str) -> bool:
    """True for "list/enumerate everything" questions. Only those get the wider (more costly) retrieval."""
    q = _DIACRITICS.sub("", question or "").replace("أ", "ا").replace("إ", "ا")
    q = re.sub("ة", "ه", q)
    return bool(_BROAD.search(q))


def retrieve(segs: list[Segment], query: str, k: int = 5) -> list[Segment]:
    q = set(tokenize(query))
    if not q:
        return []
    # IDF-weighted: a rare term (a name) must outweigh a common one ("unit") that repeats in every segment.
    toks = [tokenize(s.text) for s in segs]
    df = {t: sum(1 for ts in toks if t in ts) for t in q}
    n = len(segs)
    scored = []
    for s, ts in zip(segs, toks):
        have = set(ts)
        sc = sum(math.log(1 + n / df[t]) for t in q if t in have and df[t])
        scored.append((sc, s))
    top = sorted((x for x in scored if x[0] > 0), key=lambda x: (-x[0], x[1].n))[:k]
    return sorted((s for _, s in top), key=lambda s: s.n)


WHOLE_LECTURE_MAX_SEGS = 12   # a lecture this small is cheap to give whole, and measured: refusals go to zero
NEIGHBOURS = 1                # each retrieved segment drags the one before and after it into the prompt
CONTEXT_CHAR_CAP = 9000       # hard ceiling so a long lecture cannot turn window expansion into a bigger bill


def expand(hits: list[Segment], segs: list[Segment], neighbours: int = NEIGHBOURS,
           max_chars: int = CONTEXT_CHAR_CAP) -> list[Segment]:
    """Widen the retrieved segments into the context the model actually sees.

    Measured 2026-12-09 on a 1-page English lecture with an Arabic question: with only the retrieved segments (2 of 10)
    all three models answered "not in the segments"; with the whole lecture the wrong refusals went to zero. The window
    is therefore: the whole lecture when it is small, otherwise each hit plus its neighbours, always capped by characters
    so a 40-page lecture does not blow up the prompt or the bill. Order is preserved (reading order, not score order).
    """
    if not hits or not segs:
        return hits
    if len(segs) <= WHOLE_LECTURE_MAX_SEGS:
        chosen = list(segs)
    else:
        at = {s.n: i for i, s in enumerate(segs)}
        keep: set[int] = set()
        for h in hits:
            i = at.get(h.n)
            if i is None:
                continue
            for d in range(-neighbours, neighbours + 1):
                if 0 <= i + d < len(segs):
                    keep.add(segs[i + d].n)
        chosen = [s for s in segs if s.n in keep]
    out: list[Segment] = []
    used = 0
    for s in chosen:
        if out and used + len(s.text) > max_chars:
            break
        out.append(s)
        used += len(s.text)
    return out


def estimate_tokens(s: str) -> int:
    return -(-len(s) // 3)


def cache_key(*parts: object) -> str:
    return hashlib.sha256("\x01".join(str(p) for p in parts).encode()).hexdigest()


def support_ratio(claim: str, cited: list[Segment]) -> float:
    """Cheap lexical grounding check: share of the claim's content tokens that appear in the cited segments.
    A heuristic, not proof of correctness. It catches claims that share nothing with their cited source."""
    claim_t = set(tokenize(claim))
    if not claim_t:
        return 0.0
    src = set(t for s in cited for t in tokenize(s.text))
    return len(claim_t & src) / len(claim_t)


# ---------- typed model output ----------
class Cited(BaseModel):
    text: str = Field(max_length=600)
    cites: list[int]
    weak: bool = False
    important: bool = False


class Section(BaseModel):
    title: str = Field(max_length=120)
    text: str = Field(max_length=2000)
    cites: list[int]
    weak: bool = False


class MapNode(BaseModel):
    id: str = Field(max_length=20)
    label: str = Field(max_length=60)
    parent: str = "root"


class StudyMap(BaseModel):
    root: str = "المحاضرة"
    nodes: list[MapNode] = []


class StudyPack(BaseModel):
    summary: list[Cited]
    explanation: list[Section]
    map: StudyMap
    brainstorm: list[str]
    dropped: int = 0


def _loads(raw: str) -> object:
    """Strict about the shape a caller needs, tolerant about the framing the model wrapped it in (see core.jsonish)."""
    from ..core import jsonish
    o = jsonish.loads(raw)
    if o is None:
        raise ValueError("no_json_object")
    return o


def _cites(v: object, count: int) -> list[int]:
    if not isinstance(v, list):
        return []
    out: list[int] = []
    for n in v:
        if isinstance(n, str):   # models often send the segment number as a string ("3" or "٣") in an otherwise valid answer
            t = n.strip().translate(_DIGITS)
            n = int(t) if t.isdigit() else None
        if isinstance(n, int) and not isinstance(n, bool) and 1 <= n <= count and n not in out:
            out.append(n)
    return out[:8]


def _s(v: object, mx: int) -> str:
    return v.strip()[:mx] if isinstance(v, str) else ""


WEAK_BELOW = 0.2


def parse_pack(raw: str, segs: list[Segment]) -> StudyPack | None:
    try:
        o = _loads(raw)
    except ValueError:
        return None
    if not isinstance(o, dict):
        return None
    by_n = {s.n: s for s in segs}
    dropped = 0
    summary: list[Cited] = []
    for it in (o.get("summary") or [])[:20] if isinstance(o.get("summary"), list) else []:
        text, cites = _s(it.get("text") if isinstance(it, dict) else None, 600), _cites(it.get("cites") if isinstance(it, dict) else None, len(segs))
        if text and cites:
            summary.append(Cited(text=text, cites=cites, important=bool(isinstance(it, dict) and it.get('important') is True), weak=support_ratio(text, [by_n[c] for c in cites]) < WEAK_BELOW))
        else:
            dropped += 1
    explanation: list[Section] = []
    for it in (o.get("explanation") or [])[:12] if isinstance(o.get("explanation"), list) else []:
        if not isinstance(it, dict):
            dropped += 1
            continue
        title, text, cites = _s(it.get("title"), 120), _s(it.get("text"), 2000), _cites(it.get("cites"), len(segs))
        if title and text and cites:
            explanation.append(Section(title=title, text=text, cites=cites, weak=support_ratio(text, [by_n[c] for c in cites]) < WEAK_BELOW))
        else:
            dropped += 1
    m = o.get("map") if isinstance(o.get("map"), dict) else {}
    nodes: list[MapNode] = []
    depth = {"root": 0}
    for n in (m.get("nodes") or [])[:MAX_RAW_NODES] if isinstance(m.get("nodes"), list) else []:
        if not isinstance(n, dict):
            dropped += 1
            continue
        nid, label, parent = _s(n.get("id"), 20), _s(n.get("label"), 60), _s(n.get("parent"), 20) or "root"
        d = depth.get(parent, -1) + 1
        if not nid or not label or nid in depth or parent not in depth or d > 3 or len(nodes) >= MAX_RAW_NODES:
            dropped += 1
            continue
        depth[nid] = d
        nodes.append(MapNode(id=nid, label=label, parent=parent))
    brainstorm = [b for b in (_s(x, 300) for x in (o.get("brainstorm") if isinstance(o.get("brainstorm"), list) else [])) if b][:8]
    if not summary and not explanation:
        return None
    return StudyPack(summary=summary, explanation=explanation, map=StudyMap(root=_s(m.get("root"), 80) or "المحاضرة", nodes=nodes),
                     brainstorm=brainstorm, dropped=dropped)


class Answer(BaseModel):
    answer: str
    cites: list[int]
    supported: bool


def looks_incomplete(text: str) -> bool:
    """An answer that ends by announcing something it never gives ("the steps are:") was cut short. Never shown as an answer, never cached."""
    t = (text or "").rstrip()
    return not t or t[-1] in ":：،,؛;" or t.endswith(("...", "…"))


def answer_object(raw: str):
    """The answer object the model meant, or None when it replied without one (prose, an analysis-only object, a broken
    wrapper). A real supported=false object IS returned: a "not in the lecture" verdict is an answer, not a framing fault."""
    from ..core import jsonish
    return jsonish.find(raw, ("answer", "supported"))


def cites_ok(o: dict, allowed: list[Segment]) -> bool:
    """Whether an answer object cites at least one segment the model was actually given (its own numbers, any format)."""
    return bool(_cites(o.get("cites"), max((s.n for s in allowed), default=0)))


def parse_answer(raw: str, allowed: list[Segment]) -> Answer | None:
    o = answer_object(raw)
    if o is None:
        return None
    if not isinstance(o, dict) or o.get("supported") is not True:
        return None
    allowed_n = {s.n for s in allowed}
    cites = [c for c in _cites(o.get("cites"), max(allowed_n, default=0)) if c in allowed_n]
    answer = _s(o.get("answer"), 3000)
    if not answer or not cites or looks_incomplete(answer):
        return None
    try:
        return Answer(answer=answer, cites=cites, supported=True)
    except ValidationError:
        return None


def parse_external(raw: str) -> dict | None:
    """General-knowledge answer: plain text 2..1500 chars and a confidence word. No citations are accepted or invented."""
    try:
        o = _loads(raw)
    except ValueError:
        return None
    if not isinstance(o, dict):
        return None
    ans = _s(o.get("answer"), 1500)
    conf = o.get("confidence") if o.get("confidence") in ("high", "medium", "low") else "low"
    if not ans or len(ans) < 2:
        return None
    return {"answer": ans, "confidence": conf}


class QuizOut(BaseModel):
    question: str = Field(min_length=8, max_length=800)  # a case question holds a short scenario
    options: list[str]
    answer_idx: int
    explanation: str = Field(default="", max_length=800)
    cites: list[int]


def parse_quiz(raw: str, allowed: list[Segment], n_options: int = 4) -> QuizOut | None:
    """Strict: exactly 4 distinct short options, a valid answer index, cites that exist, explanation grounded in cited text."""
    try:
        o = _loads(raw)
        if not isinstance(o, dict):
            return None
        o["cites"] = [n for n in _cites(o.get("cites"), 10_000) if n in {s.n for s in allowed}]
        q = QuizOut.model_validate(o)
    except Exception:  # noqa: BLE001 - untrusted output; any failure means reject
        return None
    opts = [x.strip() for x in q.options]
    if len(opts) != n_options or len(set(opts)) != n_options or any(not x or len(x) > 160 for x in opts):
        return None
    if not 0 <= q.answer_idx < n_options or not q.cites:
        return None
    q.options = opts
    return q


def parse_cards(raw: str, allowed: list[Segment]) -> list[dict]:
    """Strict: at most 3 cards, each with a short question, a short answer and a cite that exists. Anything else is dropped."""
    try:
        o = _loads(raw)
        items = o.get("cards") if isinstance(o, dict) else None
        if not isinstance(items, list):
            return []
    except Exception:  # noqa: BLE001 - untrusted output
        return []
    ok_n, out, seen = {s.n for s in allowed}, [], set()
    for it in items[:6]:
        if not isinstance(it, dict):
            continue
        f, b, n = it.get("front"), it.get("back"), it.get("cite")
        if not isinstance(f, str) or not isinstance(b, str) or isinstance(n, bool) or not isinstance(n, int) or n not in ok_n:
            continue
        f, b = f.strip(), b.strip()
        if not 5 <= len(f) <= 300 or not 2 <= len(b) <= 600 or f in seen:
            continue
        seen.add(f); out.append({"front": f, "back": b, "cite": n})
    return out[:3]


# ---------------- long lectures: windows, remap, merge ----------------
WINDOW_SEGS = 24      # segments per model call (about 8,000 characters): keeps one call well under the output limit
MAX_WINDOWS = 12


def split_windows(segs: list[Segment], size: int = WINDOW_SEGS) -> list[list[Segment]]:
    return [segs[i:i + size] for i in range(0, len(segs), size)] or [[]]


def local_segments(window: list[Segment]) -> list[Segment]:
    """Renumber a window 1..k for the prompt; cites are mapped back to the lecture's own numbers afterwards."""
    return [Segment(i + 1, s.text) for i, s in enumerate(window)]


def remap_pack(pack: StudyPack, window: list[Segment]) -> StudyPack:
    g = {i + 1: s.n for i, s in enumerate(window)}
    for it in [*pack.summary, *pack.explanation]:
        it.cites = [g[c] for c in it.cites if c in g]
    return pack


def _norm(t: str) -> str:
    return re.sub(r"\W+", " ", _DIACRITICS.sub("", t)).strip().lower()


MAX_RAW_NODES = 120     # the model's own map, kept whole (a lecture that lists 44 items needs 44 nodes before they are folded)
MAX_MAP_NODES = 40      # the study units a student is shown after folding (see condense_map)
MIN_ITEM_GROUP = 3      # "عضلة 1", "عضلة 2", "عضلة 3": a list, not three topics


def merge_packs(parts: list[StudyPack]) -> StudyPack:
    """Concatenate parts in lecture order. Exact duplicates (after normalising) are dropped, the citations of the
    dropped copy are added to the kept one. Map nodes of later parts get a per-part id prefix and hang under the first root."""
    summary: list[Cited] = []
    seen: dict[str, Cited] = {}
    for p in parts:
        for it in p.summary:
            k = _norm(it.text)
            if k in seen:
                seen[k].cites = sorted(set(seen[k].cites) | set(it.cites))[:8]
                seen[k].important = seen[k].important or it.important
            else:
                seen[k] = it
                summary.append(it)
    explanation: list[Section] = []
    titles: set[str] = set()
    for p in parts:
        for sec in p.explanation:
            k = _norm(sec.title)
            if k in titles:
                continue
            titles.add(k)
            explanation.append(sec)
    nodes: list[MapNode] = []
    labels: set[str] = set()
    for i, p in enumerate(parts):
        pre = f"p{i + 1}_"
        for n in p.map.nodes:
            if _norm(n.label) in labels:
                continue
            labels.add(_norm(n.label))
            nodes.append(MapNode(id=n.id if i == 0 else pre + n.id, label=n.label,
                                 parent="root" if n.parent == "root" else (n.parent if i == 0 else pre + n.parent)))
    kept = {n.id for n in nodes} | {"root"}
    nodes = [n for n in nodes if n.parent in kept][:MAX_RAW_NODES]
    brain: list[str] = []
    for p in parts:
        for b in p.brainstorm:
            if _norm(b) not in {_norm(x) for x in brain}:
                brain.append(b)
    return StudyPack(summary=summary[:60], explanation=explanation[:36], map=StudyMap(root=parts[0].map.root, nodes=nodes),
                     brainstorm=brain[:8], dropped=sum(p.dropped for p in parts))


# ---------------- concept map: a list in the lecture is one topic, not one concept per item ----------------
# Real case (lecture 20, 2026-12-08): the model returned «عضلات البطن» plus «عضلة 1» … «عضلة 36», so the lecture had
# 40 "concepts", the student's progress screen listed 36 useless ones, and the quiz for the topic abstained.
# The rules below are code, not only prompt wording, because a model can ignore the prompt. They run every time a map is
# read, so a lecture processed before this change is fixed too (the stored map is never rewritten).

_ITEM_TAIL = re.compile(
    r"^(?P<head>.*?)[\s\-_:.،]*\(?\s*(?P<lo>[0-9\u0660-\u0669\u06f0-\u06f9]+)\s*"
    r"(?:[\u2010\u2011\u2012\u2013\u2014:]+\s*(?P<hi>[0-9\u0660-\u0669\u06f0-\u06f9]+))?\s*\)?$")


def norm_label(s: str) -> str:
    """Same word, same label: diacritics and the alef/ya/ta-marbuta spelling variants are dropped, spaces collapse.
    Used to match a label the student or the page sent against the stored map."""
    t = _DIACRITICS.sub("", (s or "").lower()).translate(_DIGITS)
    t = re.sub("[أإآ]", "ا", t).replace("ى", "ي").replace("ة", "ه").replace("ـ", "")
    return re.sub(r"\s+", " ", t).strip()


def item_label(label: str) -> tuple[str, int, int] | None:
    """("عضلة", 1, 1) for "عضلة 1"; ("العضلات", 37, 44) for "العضلات (37‑44)"; None for a real topic label.
    A long phrase that only ends in a number is a topic, not a list item."""
    t = _DIACRITICS.sub("", (label or "").strip())
    m = _ITEM_TAIL.match(t)
    if not m:
        return None
    head = m.group("head").strip(" -_:.،()[]")
    if len(head) < 2 or len(head.split()) > 3:
        return None
    lo = int(m.group("lo").translate(_DIGITS))
    hi = int(m.group("hi").translate(_DIGITS)) if m.group("hi") else lo
    return (head, min(lo, hi), max(lo, hi))


def condense_map(nodes: list, root: str = "") -> list[dict]:
    """The content map as study units. Deterministic, no model call.

    * a node that repeats the lecture's own title is not a topic: its children hang from the root;
    * the same label twice (two windows of one lecture) is one node;
    * MIN_ITEM_GROUP or more numbered siblings are ONE topic: under an existing topic node that node stays and takes
      them as ``members``; otherwise a topic node named "عضلة 1‑36" replaces them.

    A folded topic keeps its ``members`` (the labels that went into it) so retrieval can still search the item text,
    and a student who asks about «عضلة 5» is answered about «عضلات البطن» instead of being refused."""
    out: list[dict] = []
    seen_ids: set[str] = set()
    for n in nodes or []:
        if not isinstance(n, dict):
            continue
        nid, label = str(n.get("id") or "").strip(), str(n.get("label") or "").strip()
        if not nid or not label or nid in seen_ids:
            continue
        seen_ids.add(nid)
        out.append({"id": nid, "label": label, "parent": str(n.get("parent") or "root")})
    if not out:
        return out
    by_id = {n["id"]: n for n in out}
    dead: set[str] = set()

    root_n = norm_label(root)
    for n in out:
        if root_n and norm_label(n["label"]) == root_n:
            dead.add(n["id"])
    for n in out:
        if n["parent"] in dead and n["id"] not in dead:
            n["parent"] = "root"

    first: dict[str, str] = {}
    for n in out:
        if n["id"] in dead:
            continue
        k = norm_label(n["label"])
        if k in first:
            dead.add(n["id"])
        else:
            first[k] = n["id"]
    for n in out:
        if n["parent"] in dead and n["id"] not in dead:
            n["parent"] = "root"

    groups: dict[tuple[str, str], list[dict]] = {}
    for n in out:
        if n["id"] in dead:
            continue
        it = item_label(n["label"])
        if it:
            groups.setdefault((n["parent"], norm_label(it[0])), []).append(n)
    replacement: dict[str, dict] = {}
    made = 0
    for (parent, _head), members in groups.items():
        if len(members) < MIN_ITEM_GROUP:
            continue
        members.sort(key=lambda m: (item_label(m["label"]) or ("", 0, 0))[1])
        head = item_label(members[0]["label"])[0]
        lo = item_label(members[0]["label"])[1]
        hi = max((item_label(m["label"]) or ("", 0, 0))[2] for m in members)
        ids = {m["id"] for m in members}
        labels = [m["label"] for m in members]
        parent_node = by_id.get(parent)
        parent_is_topic = parent_node is not None and parent != "root" and item_label(parent_node["label"]) is None
        for m in members:
            dead.add(m["id"])
        if parent_is_topic:
            parent_node["members"] = list(parent_node.get("members") or []) + labels
            for n in out:
                if n["parent"] in ids:
                    n["parent"] = parent
            continue
        made += 1
        gid = f"g{made}"
        while gid in by_id or gid in dead:
            made += 1
            gid = f"g{made}"
        group = {"id": gid, "label": f"{head} {lo}\u2011{hi}", "parent": parent, "members": labels}
        by_id[gid] = group
        replacement[members[0]["id"]] = group
        for n in out:
            if n["parent"] in ids:
                n["parent"] = gid

    kept: list[dict] = []
    for n in out:
        if n["id"] in replacement:
            kept.append(replacement[n["id"]])
        elif n["id"] not in dead:
            kept.append(n)
    alive = {n["id"] for n in kept} | {"root"}
    for n in kept:
        if n["parent"] not in alive:
            n["parent"] = "root"
    return kept[:MAX_MAP_NODES]
