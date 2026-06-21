import threading
import time
from pathlib import Path

import pytest

from agent.jobs import JobConflictError, JobManager
from agent.evolution import utils


def _wait_for_status(manager, job_id, statuses, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = manager.get_job(job_id)
        if job and job["status"] in statuses:
            return job
        time.sleep(0.01)
    raise AssertionError(f"job did not reach {statuses}")


def _wait_for_event(manager, job_id, event_type, timeout=2.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        events = manager.events_since(job_id, 0)
        if any(event["type"] == event_type for event in events):
            return events
        time.sleep(0.01)
    raise AssertionError(f"job did not emit {event_type}")


def test_events_can_be_replayed_after_subscriber_disconnect(tmp_path):
    manager = JobManager(tmp_path / "jobs")
    release = threading.Event()

    def runner(emit, register_cancel):
        emit({"type": "thinking", "data": {"text": "one"}})
        release.wait(timeout=1)
        emit({"type": "response", "data": {"text": "done"}})

    job = manager.create_job("test", "project", runner)
    _wait_for_status(manager, job["job_id"], {"running"})
    first = _wait_for_event(manager, job["job_id"], "thinking")
    assert any(event["type"] == "thinking" for event in first)
    cursor = first[-1]["event_id"]

    release.set()
    _wait_for_status(manager, job["job_id"], {"completed"})
    replay = manager.events_since(job["job_id"], cursor)

    assert any(event["type"] == "response" for event in replay)
    assert replay[-1]["type"] == "job_status"
    assert replay[-1]["data"]["status"] == "completed"


def test_explicit_cancel_invokes_registered_callback(tmp_path):
    manager = JobManager(tmp_path / "jobs")
    cancelled = threading.Event()

    def runner(emit, register_cancel):
        register_cancel(cancelled.set)
        cancelled.wait(timeout=1)

    job = manager.create_job("test", "project", runner)
    _wait_for_status(manager, job["job_id"], {"running"})
    manager.cancel(job["job_id"])
    assert cancelled.wait(timeout=1)
    completed = _wait_for_status(manager, job["job_id"], {"cancelled"})
    assert completed["status"] == "cancelled"


def test_only_one_job_can_be_active(tmp_path):
    manager = JobManager(tmp_path / "jobs")
    release = threading.Event()

    def runner(emit, register_cancel):
        release.wait(timeout=1)

    first = manager.create_job("one", "project-a", runner)
    _wait_for_status(manager, first["job_id"], {"running"})

    with pytest.raises(JobConflictError) as exc:
        manager.create_job("two", "project-b", runner)
    assert exc.value.active_job_id == first["job_id"]

    release.set()
    _wait_for_status(manager, first["job_id"], {"completed"})


def test_job_state_write_retries_transient_windows_replace_error(monkeypatch, tmp_path):
    calls = {"count": 0}
    real_replace = utils.os.replace

    def flaky_replace(src, dst):
        if Path(dst).name == "job.json" and calls["count"] == 0:
            calls["count"] += 1
            raise PermissionError(5, "拒绝访问。", str(src))
        return real_replace(src, dst)

    monkeypatch.setattr(utils.os, "replace", flaky_replace)
    manager = JobManager(tmp_path / "jobs")

    def runner(emit, register_cancel):
        emit({"type": "response", "data": {"text": "ok"}})

    job = manager.create_job("test", "project", runner)
    completed = _wait_for_status(manager, job["job_id"], {"completed"})

    assert completed["status"] == "completed"
    assert calls["count"] == 1
