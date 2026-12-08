"""The simplification style keeps the medical term as written; only the explanation around it is simplified."""
from __future__ import annotations

import re

from app.knowledge.simplify import EXAMPLES, STYLE_GUIDE

LATIN = re.compile(r"[A-Za-z][A-Za-z0-9\-]{2,}")


def test_the_guide_forbids_translating_a_core_concept():
    assert "المفاهيم الأساسية ما بتترجمش" in STYLE_GUIDE
    assert "ممنوع تبدّل المصطلح بكلمة دارجة" in STYLE_GUIDE
    assert "متعملش ترجمة من عندك" in STYLE_GUIDE


def test_the_worked_examples_keep_every_latin_term_their_source_used():
    assert EXAMPLES
    for ex in EXAMPLES:
        assert ex["blocks"].strip() and ex["sentences"]
        for s in ex["sentences"]:
            assert s["refs"], s                                   # every sentence names its reference
            for term in LATIN.findall(s["text"]):
                assert term in ex["blocks"], f"{term} is not in the source block: {s['text']}"


def test_the_examples_never_claim_to_be_a_source():
    assert "STYLE ONLY" in __import__("app.knowledge.simplify", fromlist=["x"]).__doc__
