"""Original file -> Markdown, with honest verification before the original is deleted.

What conversion means here (and what it does NOT):
  * text/markdown: kept as text. Verified by length.
  * PDF with a text layer: text extracted per page. Pages that carry images or have no extractable text are
    NOT converted; the file only proceeds if the student explicitly accepted that images/figures are lost.
  * audio: an AI transcript. It is lossy and may contain errors; it is never described as lossless.
No OCR or image understanding is claimed.
"""
from __future__ import annotations
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

CHUNK_SECONDS = 600
MIN_CHARS_PER_MIN = 15  # a transcript sparser than this is treated as failed (silence or a broken transcription)


class ConversionError(Exception):
    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def sniff_image(data: bytes) -> str | None:
    """MIME type of a JPEG, PNG or WebP photo from its first bytes (never from the file name), else None."""
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def sniff_kind(data: bytes) -> str | None:
    if sniff_image(data):
        return "image"
    if data[:5] == b"%PDF-":
        return "pdf"
    if b"\x00" not in data[:4096]:
        try:
            data[:200000].decode("utf-8")
            return "text"
        except UnicodeDecodeError:
            pass
    return "audio" if probe_duration(data) else None


def probe_duration(data: bytes) -> float | None:
    with tempfile.NamedTemporaryFile(suffix=".bin") as f:
        f.write(data)
        f.flush()
        return probe_path(f.name)


def probe_path(path: str) -> float | None:
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "format=duration",
                            "-of", "default=nw=1:nk=1", path], capture_output=True, text=True, timeout=30)
        d = float(r.stdout.strip())
        return d if d > 0 else None
    except (ValueError, subprocess.SubprocessError, FileNotFoundError):
        return None


def clean_text(s: str) -> str:
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", s.replace("\r\n", "\n"))
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def text_to_md(data: bytes) -> str:
    md = clean_text(data.decode("utf-8", errors="strict"))
    if len(md) < 20:
        raise ConversionError("too_little_text")
    return md


@dataclass
class PdfResult:
    md: str
    image_pages: list[int]


def pdf_to_md(path: str, accept_loss: bool) -> PdfResult:
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ConversionError("pdf_encrypted")
        pages = []
        lossy: list[int] = []
        for i, page in enumerate(reader.pages, 1):
            txt = clean_text(page.extract_text() or "")
            try:
                has_images = len(page.images) > 0
            except Exception:  # noqa: BLE001 - unreadable image objects count as images
                has_images = True
            if has_images or len(txt) < 20:
                lossy.append(i)
            pages.append(f"## صفحة {i}\n\n{txt}" if txt else f"## صفحة {i}\n\n_(لا يوجد نص قابل للاستخراج في الصفحة دي)_")
    except PdfReadError as e:
        raise ConversionError("pdf_unreadable") from e
    md = "\n\n".join(pages)
    if sum(len(p) for p in pages) < 40 or all(i in lossy for i in range(1, len(pages) + 1)) and len(md) < 200:
        raise ConversionError("no_text_layer")
    if lossy and not accept_loss:
        raise ConversionError("image_content_not_converted")
    return PdfResult(md, lossy)


def split_audio(path: str, workdir: str) -> list[tuple[Path, float]]:
    """Re-encode to small mono opus and cut into chunks. Returns (file, minutes) pairs."""
    out = Path(workdir) / "c%03d.ogg"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", path, "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", "24k",
                    "-f", "segment", "-segment_time", str(CHUNK_SECONDS), str(out)], check=True, timeout=1800)
    files = sorted(Path(workdir).glob("c*.ogg"))
    res = []
    for f in files:
        d = probe_path(str(f)) or 0
        res.append((f, d / 60))
    if not res:
        raise ConversionError("audio_unreadable")
    return res


def chunks_to_md(texts: list[str], minutes: list[float]) -> str:
    parts, start = [], 0.0
    for i, (t, m) in enumerate(zip(texts, minutes), 1):
        parts.append(f"## الجزء {i} (من الدقيقة {int(start)})\n\n{clean_text(t)}")
        start += m
    return "\n\n".join(parts)


def verify_transcript(md: str, total_minutes: float) -> None:
    body = re.sub(r"^## .*$", "", md, flags=re.M)
    if len(body.strip()) < max(20.0, total_minutes * MIN_CHARS_PER_MIN):
        raise ConversionError("transcript_too_short")
