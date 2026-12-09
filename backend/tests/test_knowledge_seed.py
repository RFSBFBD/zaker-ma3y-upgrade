"""The seed library: every entry carries a licence the platform may use, and loads as a draft."""
from __future__ import annotations

import pathlib

import pytest

from app.knowledge import licences, seed
from app.knowledge.chunking import chunk_text
from conftest import make_user

ROOT, ENTRIES = seed.read_manifest()


def test_the_manifest_has_entries_and_relative_paths():
    assert ENTRIES, "seed manifest is empty"
    for e in ENTRIES:
        assert not str(e["file"]).startswith("/"), e["file"]
        assert (ROOT / e["file"]).is_file(), e["file"]


def test_every_seed_source_has_a_licence_we_may_use_and_a_credit_line():
    for e in ENTRIES:
        assert licences.is_allowed(e["licence"]), f"{e['file']}: {e['licence']}"
        line = licences.credit_line(title=e["title"], authors=e["authors"], publisher=e["publisher"],
                                    year=e["year"], licence=e["licence"], url=e["url"])
        assert len(line) > 20 and e["url"].startswith("https://"), e["file"]


def test_every_seed_source_chunks_into_citable_pieces():
    for e in ENTRIES:
        text = (ROOT / e["file"]).read_text(encoding="utf-8")
        chunks = chunk_text(text)
        assert len(chunks) >= 2, e["file"]
        substantial = [c for c in chunks if len(c["text"].strip()) > 200]
        assert substantial, e["file"]
        assert all(c["heading"] for c in substantial), e["file"]


def test_loading_creates_drafts_and_skips_a_refused_licence_without_stopping(db, tmp_path):
    admin = make_user(db, phone="01280090201", role="admin", faculty="pharmacy")
    body = (ROOT / ENTRIES[0]["file"]).read_text(encoding="utf-8")
    (tmp_path / "ok.md").write_text(body, encoding="utf-8")
    (tmp_path / "nc.md").write_text(body, encoding="utf-8")
    good = dict(ENTRIES[0]); good["file"] = "ok.md"
    bad = dict(ENTRIES[0]); bad["file"] = "nc.md"; bad["licence"] = "cc-by-nc-4.0"
    (tmp_path / "manifest.json").write_text(__import__("json").dumps({"sources": [good, bad]}), encoding="utf-8")
    out = seed.load_seed(db, admin, tmp_path / "manifest.json")
    assert [c["title"] for c in out["created"]] == [good["title"]], out
    assert out["created"][0]["status"] == "draft"           # nothing is quoted before an admin publishes it
    assert out["skipped"] == [{"file": "nc.md", "reason": "licence_not_allowed"}]


def test_a_missing_file_is_reported_not_fatal(db, tmp_path):
    admin = make_user(db, phone="01280090202", role="admin", faculty="pharmacy")
    e = dict(ENTRIES[0]); e["file"] = "gone.md"
    (tmp_path / "manifest.json").write_text(__import__("json").dumps({"sources": [e]}), encoding="utf-8")
    out = seed.load_seed(db, admin, tmp_path / "manifest.json")
    assert out["created"] == [] and out["skipped"] == [{"file": "gone.md", "reason": "file_missing"}]
