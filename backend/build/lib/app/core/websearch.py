"""Free web lookup for the chat's 'outside' mode: Wikipedia's public API (no key, no cost). Text is CC BY-SA 4.0, so it is shown with
its title, URL and licence. Only the question's words are sent out: never lecture text, never the student's identity."""
from __future__ import annotations
import re
import httpx

import os
# Wikimedia requires a descriptive User-Agent with a way to contact the operator. Set NIBRAS_CONTACT (an email or the site URL) when deploying.
UA = f"NibrasStudy/1.0 ({os.environ.get('NIBRAS_CONTACT', 'https://github.com/RFSBFBD/zaker-ma3y-upgrade')}; educational study app) httpx"
LICENCE = "CC BY-SA 4.0"
MAX_PASSAGES = 3
MAX_CHARS = 1400


def lang_for(q: str) -> str:
    return "ar" if re.search(r"[\u0600-\u06FF]", q) else "en"


_EN_STOP = set("what is are the a an of in on to how does do why which who when where explain describe tell me about function role".split())


def clean_query(q: str) -> str:
    """Wikipedia search works on keywords, not questions: drop question and function words, keep the content words as written."""
    from ..orchestration.study import tokenize
    words = [w for w in re.split(r"[^\w]+", q) if w]
    if re.search(r"[\u0600-\u06FF]", q):
        keep = [w for w in words if tokenize(w)]
    else:
        keep = [w for w in words if w.lower() not in _EN_STOP]
    return " ".join(keep[:8]) or q


def search(q: str, lang: str | None = None, client: httpx.Client | None = None) -> list[dict]:
    """Returns [{title, url, text, licence}] (up to 3). Empty on any failure: the caller then says nothing was found, never guesses."""
    lang = lang or lang_for(q)
    own = client is None
    c = client or httpx.Client(timeout=8, headers={"User-Agent": UA})
    try:
        r = c.get(f"https://{lang}.wikipedia.org/w/api.php", params={
            "action": "query", "format": "json", "generator": "search", "gsrsearch": clean_query(q), "gsrlimit": MAX_PASSAGES,
            "prop": "extracts|info", "exintro": 1, "explaintext": 1, "exchars": MAX_CHARS, "exlimit": "max", "inprop": "url"})
        r.raise_for_status()
        pages = sorted((r.json().get("query") or {}).get("pages", {}).values(), key=lambda p: p.get("index", 99))
        return [{"title": p["title"], "url": p["fullurl"], "text": (p.get("extract") or "").strip(), "licence": LICENCE}
                for p in pages if p.get("extract") and p.get("fullurl", "").startswith(f"https://{lang}.wikipedia.org/")]
    except Exception:
        return []
    finally:
        if own:
            c.close()
