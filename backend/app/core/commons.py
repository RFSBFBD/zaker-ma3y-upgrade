"""Wikimedia Commons import for the admin: fetch ONE named file with its licence and author from the public API (no key, free).
Only open licences are accepted (same list as the library); anything else is refused with the reason. The item always lands as a DRAFT."""
from __future__ import annotations
import html
import os
import re
import httpx

API = "https://commons.wikimedia.org/w/api.php"
UA = f"NibrasStudy/1.0 ({os.environ.get('NIBRAS_CONTACT', 'https://github.com/RFSBFBD/zaker-ma3y-upgrade')}; educational study app) httpx"
IMAGE_HOSTS = ("upload.wikimedia.org", "thumb.wikimedia.org")
MAX_BYTES = 400_000

_LIC = [(r"^cc0", "CC0-1.0"), (r"^(public domain|pd\b|pd-)", "PD"), (r"^cc[ -]by[ -]sa[ -]4\.0", "CC-BY-SA-4.0"), (r"^cc[ -]by[ -]sa[ -]3\.0", "CC-BY-SA-3.0"),
        (r"^cc[ -]by[ -]4\.0", "CC-BY-4.0"), (r"^cc[ -]by[ -]3\.0", "CC-BY-3.0")]


class CommonsError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def map_license(short: str) -> str | None:
    s = (short or "").strip().lower()
    if "nc" in s.split() or " nc" in s or "-nc" in s or " nd" in s or "-nd" in s:
        return None          # non-commercial / no-derivatives: never allowed
    for pat, code in _LIC:
        if re.match(pat, s):
            return code
    return None


def _text(v: str) -> str:
    return html.unescape(re.sub(r"<[^>]+>", "", v or "")).strip()


def normalise_title(t: str) -> str:
    t = t.strip()
    m = re.match(r"https?://commons\.wikimedia\.org/wiki/(File:.+)$", t)
    if m:
        from urllib.parse import unquote
        t = unquote(m.group(1))
    if not t.lower().startswith("file:"):
        raise CommonsError("not_a_commons_file")
    return t.replace("_", " ")[:200]


def fetch(title: str, client: httpx.Client | None = None) -> dict:
    title = normalise_title(title)
    own = client is None
    c = client or httpx.Client(timeout=15, headers={"User-Agent": UA}, follow_redirects=False)
    try:
        for width in (640, 480, 320):
            r = c.get(API, params={"action": "query", "format": "json", "titles": title, "prop": "imageinfo", "iiprop": "url|extmetadata|mime|size",
                                   "iiurlwidth": width, "iiextmetadatafilter": "LicenseShortName|Artist|AttributionRequired"})
            r.raise_for_status()
            pages = list((r.json().get("query") or {}).get("pages", {}).values())
            if not pages or "imageinfo" not in pages[0]:
                raise CommonsError("file_not_found")
            info = pages[0]["imageinfo"][0]
            md = info.get("extmetadata", {})
            lic = map_license(md.get("LicenseShortName", {}).get("value", ""))
            if not lic:
                raise CommonsError("license_not_allowed")
            author = _text(md.get("Artist", {}).get("value", "")) or "Unknown"
            url = info.get("thumburl") or info.get("url") or ""
            host = re.match(r"https://([^/]+)/", url)
            if not host or host.group(1) not in IMAGE_HOSTS:
                raise CommonsError("bad_image_host")
            img = c.get(url)
            img.raise_for_status()
            if len(img.content) <= MAX_BYTES:
                short = _text(md.get("LicenseShortName", {}).get("value", ""))
                return {"title": pages[0]["title"], "source_url": info.get("descriptionurl", ""), "author": author[:200], "license": lic,
                        "attribution": f"{author[:150]}, {short}, via Wikimedia Commons"[:500], "image": img.content}
        raise CommonsError("image_too_large")
    except httpx.HTTPError:
        raise CommonsError("commons_unreachable")
    finally:
        if own:
            c.close()
