"""YouTube as a lecture source: the student pastes the link and the transcript. Nothing is fetched from YouTube.
Timestamps typed in the transcript (m:ss or h:mm:ss at the start of a line) become jump links for the cited segments."""
from __future__ import annotations
import re
from urllib.parse import parse_qs, urlparse

HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")
_TS = re.compile(r"(?m)^\s*\[?(?:(\d{1,2}):)?(\d{1,2}):(\d{2})\]?(?=\s)")


def video_id(url: str) -> str | None:
    try:
        u = urlparse(url.strip())
    except ValueError:
        return None
    if u.scheme not in ("http", "https") or (u.hostname or "").lower() not in HOSTS:
        return None
    if u.hostname.lower() == "youtu.be":
        vid = u.path.lstrip("/").split("/")[0]
    elif u.path == "/watch":
        vid = (parse_qs(u.query).get("v") or [""])[0]
    elif u.path.startswith(("/shorts/", "/embed/", "/live/")):
        vid = u.path.split("/")[2] if u.path.count("/") >= 2 else ""
    else:
        vid = ""
    return vid if _ID.match(vid) else None


def canonical(vid: str) -> str:
    return f"https://www.youtube.com/watch?v={vid}"


def first_seconds(text: str) -> int | None:
    m = _TS.search(text)
    if not m:
        return None
    h, mi, s = int(m.group(1) or 0), int(m.group(2)), int(m.group(3))
    return None if s > 59 or (m.group(1) and mi > 59) else h * 3600 + mi * 60 + s


def segment_links(transcript: str, url: str) -> dict[int, str]:
    """{segment number: link that opens the video at that time}, only for segments that start a timed line."""
    from ..orchestration.study import segment_transcript
    out: dict[int, str] = {}
    for seg in segment_transcript(transcript):
        t = first_seconds(seg.text)
        if t is not None:
            out[seg.n] = f"{url}&t={t}s"
    return out
