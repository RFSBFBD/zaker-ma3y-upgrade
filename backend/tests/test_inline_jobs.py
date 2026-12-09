"""A job enqueued by a request must start in a second, not wait for the worker's 15-minute poll."""
from __future__ import annotations

import time

import pytest
from fastapi.testclient import TestClient

from app.api import internal
from app.jobs import inline, queue, wake, worker
from app.main import app


@pytest.fixture()
def client(db):
    with TestClient(app, base_url="http://testserver") as c:
        yield c


def test_enqueue_kicks_the_job_right_away(db, monkeypatch):
    monkeypatch.setenv("MSP_INLINE_JOBS", "1")
    seen: list[int] = []
    monkeypatch.setattr(inline, "_wait_and_run", lambda job_id, wait: seen.append(job_id))
    job = queue.enqueue(db, "study_pack", {"lecture_id": 1}, "pack:inline:1")
    time.sleep(0.05)
    assert seen == [job.id]


def test_inline_can_be_turned_off_without_a_deploy(db, monkeypatch):
    monkeypatch.setenv("MSP_INLINE_JOBS", "0")
    seen: list[int] = []
    monkeypatch.setattr(inline, "_wait_and_run", lambda job_id, wait: seen.append(job_id))
    queue.enqueue(db, "study_pack", {"lecture_id": 1}, "pack:inline:2")
    time.sleep(0.05)
    assert seen == []


def test_drain_runs_queued_jobs_and_stops_when_the_queue_is_empty(db, monkeypatch):
    ran: list[int] = []
    monkeypatch.setattr(worker, "run_once", lambda db_, provider: (ran.append(1), True)[1])
    assert inline.drain(db, limit=2) == 2
    assert len(ran) == 2
    monkeypatch.setattr(worker, "run_once", lambda db_, provider: False)
    assert inline.drain(db, limit=3) == 0


def test_poke_reports_an_unwritable_wake_file_instead_of_swallowing_it(monkeypatch, caplog, tmp_path):
    blocker = tmp_path / "media"
    blocker.write_text("not a directory")
    monkeypatch.setenv("MSP_WORKER_WAKE_FILE", str(blocker / ".wake"))
    with caplog.at_level("WARNING", logger="wake"):
        wake.poke()
    assert any("wake file" in r.getMessage() for r in caplog.records)


def test_tick_refuses_an_unconfigured_or_wrong_key(client, monkeypatch):
    monkeypatch.setenv("MSP_INTERNAL_KEY", "a-long-internal-key")
    assert client.post("/api/internal/tick").status_code == 403
    assert client.post("/api/internal/tick", headers={"X-Internal-Key": "nope"}).status_code == 403


def test_tick_with_the_right_key_runs_waiting_jobs(client, monkeypatch):
    monkeypatch.setenv("MSP_INTERNAL_KEY", "a-long-internal-key")
    monkeypatch.setattr(inline, "drain", lambda limit=3: 2)
    r = client.post("/api/internal/tick", headers={"X-Internal-Key": "a-long-internal-key"})
    body = r.json()
    assert r.status_code == 200 and body["ran"] == 2 and "jobs" in body


def test_tick_is_disabled_when_no_key_is_configured(client, monkeypatch):
    monkeypatch.delenv("MSP_INTERNAL_KEY", raising=False)
    monkeypatch.setattr(internal, "_key", lambda: "")
    assert client.post("/api/internal/tick").status_code == 503
