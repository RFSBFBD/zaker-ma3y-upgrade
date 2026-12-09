"""The worker is a second process: it must resolve the AI provider the way the API does (from the database, per surface),
not from the environment only. Two things went wrong at once in production: the startup line said "NOT CONNECTED" while every
job was being served, and one lane ("summary") was used for every job type, so switching summaries off would have stopped
lecture conversion too."""
from __future__ import annotations

from app.jobs import queue, worker


def test_each_job_type_resolves_its_own_lane(db, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(worker.registry, "resolve", lambda db_, lane, *a, **k: (seen.append(lane), None)[1])
    queue.enqueue(db, "convert_lecture", {"upload_id": 999, "lecture_id": 999}, "lane:convert")
    assert worker.run_once(db, None) is True
    queue.enqueue(db, "study_pack", {"lecture_id": 999}, "lane:pack")
    assert worker.run_once(db, None) is True
    assert seen == ["convert", "summary"]


def test_the_lane_map_is_explicit():
    assert worker._lane_for("study_pack") == "summary"
    assert worker._lane_for("convert_lecture") == "convert"


def test_summary_switch_off_does_not_take_conversion_down(db):
    """`ai_off_summary` is the admin's switch for summaries. Conversion is a different surface with its own switch, so a
    photo lecture must still be processed when summaries are off."""
    from app.core.settings_store import set_setting
    from app.orchestration import registry
    from app.orchestration.provider import CloudflareProvider

    set_setting(db, "ai_off_summary", "1")
    set_setting(db, "ai_off_convert", "0")
    db.commit()
    env = lambda: CloudflareProvider("token", "0123456789abcdef0123456789abcdef")  # noqa: E731 - the env fallback stand-in
    assert registry.resolve(db, "summary", env) is None                 # the summary lane is off
    assert registry.resolve(db, "convert", env) is not None             # conversion is not
