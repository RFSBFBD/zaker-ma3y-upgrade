"""Licence whitelist for reference material.

The platform is paid, so only licences that allow commercial use are accepted: CC0, public domain, CC BY and
CC BY-SA. Non-commercial (NC) and no-derivatives (ND) licences are refused at ingestion, and so is a source
with no licence at all. This mirrors the rule already used for the illustration library (docs/FREE_SOURCES.md).
"""
from __future__ import annotations

ALLOWED: dict[str, dict[str, str]] = {
    "cc0": {"ar": "CC0 1.0 (ملكية عامة)", "en": "CC0 1.0"},
    "public-domain": {"ar": "ملكية عامة", "en": "Public domain"},
    "cc-by-3.0": {"ar": "CC BY 3.0 (نسب المصنف)", "en": "CC BY 3.0"},
    "cc-by-4.0": {"ar": "CC BY 4.0 (نسب المصنف)", "en": "CC BY 4.0"},
    "cc-by-sa-3.0": {"ar": "CC BY-SA 3.0 (نسب المصنف والمشاركة بالمثل)", "en": "CC BY-SA 3.0"},
    "cc-by-sa-4.0": {"ar": "CC BY-SA 4.0 (نسب المصنف والمشاركة بالمثل)", "en": "CC BY-SA 4.0"},
    "owner": {"ar": "محتوى مملوك للمنصة أو مرخّص لها", "en": "Owner-provided content"},
}

SHARE_ALIKE = frozenset({"cc-by-sa-3.0", "cc-by-sa-4.0"})

# Licences that look similar and are refused on purpose, with the reason shown to the admin.
REFUSED: dict[str, str] = {
    "cc-by-nc": "ترخيص NC بيمنع الاستخدام التجاري، والمنصة باشتراك.",
    "cc-by-nc-sa": "ترخيص NC بيمنع الاستخدام التجاري، والمنصة باشتراك.",
    "cc-by-nd": "ترخيص ND بيمنع التعديل أو التلخيص.",
    "cc-by-nc-nd": "ترخيص NC-ND بيمنع الاستخدام التجاري والتعديل.",
    "all-rights-reserved": "كل الحقوق محفوظة: مفيش إذن للنشر أو الاقتباس.",
    "unknown": "الترخيص مش معروف، ومفيش نشر من غير ترخيص واضح.",
}


def is_allowed(licence: str) -> bool:
    return licence in ALLOWED


def label(licence: str) -> str:
    return ALLOWED.get(licence, {}).get("ar", licence)


def needs_share_alike(licence: str) -> bool:
    """CC BY-SA: derived text we publish must carry the same licence, so the credit line has to say so."""
    return licence in SHARE_ALIKE


def refusal(licence: str) -> str:
    return REFUSED.get(licence, f"الترخيص «{licence}» مش في قائمة التراخيص المسموح بها ({', '.join(sorted(ALLOWED))}).")


def credit_line(*, title: str, authors: str, publisher: str, year: int | None, licence: str, url: str) -> str:
    """One readable credit line, built from the source metadata. Shown under every answer that uses the source."""
    bits = [title.strip()]
    if authors.strip():
        bits.append(authors.strip())
    if publisher.strip():
        bits.append(publisher.strip())
    if year:
        bits.append(str(year))
    line = "، ".join(b for b in bits if b)
    tail = f" ({label(licence)})"
    if needs_share_alike(licence):
        tail += " — المشاركة بالمثل"
    return (line + tail + (f". {url}" if url else "")).strip()
