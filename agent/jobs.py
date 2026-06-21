"""Persistent background jobs with replayable event streams."""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Callable

from agent.evolution.utils import atomic_write_json, read_json, redact, utc_now

TERMINAL_STATUSES = {"completed", "failed", "cancelled", "orphaned"}
ACTIVE_STATUSES = {"queued", "running", "cancelling"}

Emit = Callable[[dict], None]
RegisterCancel = Callable[[Callable[[], None]], None]
Runner = Callable[[Emit, RegisterCancel], None]


class JobConflictError(RuntimeError):
    def __init__(self, active_job_id: str):
        super().__init__(f"another job is already active: {active_job_id}")
        self.active_job_id = active_job_id


class JobManager:
    """Runs one background Agent job and persists every emitted event."""

    def __init__(self, root: Path, recover_orphans: bool = True):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._job_locks: dict[str, threading.RLock] = {}
        self._conditions: dict[str, threading.Condition] = {}
        self._cancel_callbacks: dict[str, Callable[[], None]] = {}
        if recover_orphans:
            self._mark_orphaned_jobs()

    def create_job(self, message: str, project_id: str, runner: Runner) -> dict:
        with self._lock:
            active = self.get_active_job()
            if active:
                raise JobConflictError(active["job_id"])

            job_id = f"job_{utc_now()[:10].replace('-', '')}_{uuid.uuid4().hex[:12]}"
            job = {
                "schema_version": 1,
                "job_id": job_id,
                "project_id": project_id or "default",
                "message": message,
                "status": "queued",
                "created_at": utc_now(),
                "started_at": None,
                "finished_at": None,
                "last_event_id": 0,
                "error": None,
            }
            self._write_job(job)
            self._condition(job_id)

        thread = threading.Thread(
            target=self._run_job,
            args=(job_id, runner),
            daemon=True,
            name=f"wpagent-{job_id}",
        )
        thread.start()
        return dict(job)

    def _run_job(self, job_id: str, runner: Runner) -> None:
        self._set_status(job_id, "running", started_at=utc_now())
        self.append_event(job_id, {"type": "job_status", "data": {"status": "running"}})

        def emit(event: dict) -> None:
            self.append_event(job_id, event)

        def register_cancel(callback: Callable[[], None]) -> None:
            with self._lock:
                self._cancel_callbacks[job_id] = callback

        try:
            runner(emit, register_cancel)
            current = self.get_job(job_id) or {}
            status = "cancelled" if current.get("status") == "cancelling" else "completed"
            self._set_status(job_id, status, finished_at=utc_now())
            self.append_event(job_id, {"type": "job_status", "data": {"status": status}})
        except Exception as exc:
            self.append_event(
                job_id,
                {"type": "error", "data": {"message": str(exc)}},
            )
            self._set_status(job_id, "failed", finished_at=utc_now(), error=str(exc))
            self.append_event(job_id, {"type": "job_status", "data": {"status": "failed"}})
        finally:
            with self._lock:
                self._cancel_callbacks.pop(job_id, None)
            self._notify(job_id)

    def append_event(self, job_id: str, event: dict) -> dict:
        lock = self._job_lock(job_id)
        with lock:
            job = self.get_job(job_id)
            if not job:
                raise KeyError(job_id)
            event_id = int(job.get("last_event_id", 0)) + 1
            record = {
                "event_id": event_id,
                "timestamp": utc_now(),
                "type": str(event.get("type", "message")),
                "data": redact(event.get("data", {})),
            }
            path = self._events_path(job_id)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
            job["last_event_id"] = event_id
            self._write_job(job)
        self._notify(job_id)
        return record

    def events_since(self, job_id: str, after_event_id: int = 0) -> list[dict]:
        if not self.get_job(job_id):
            raise KeyError(job_id)
        path = self._events_path(job_id)
        if not path.exists():
            return []
        events = []
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if int(event.get("event_id", 0)) > after_event_id:
                    events.append(event)
        return events

    def wait(self, job_id: str, timeout: float = 1.0) -> None:
        condition = self._condition(job_id)
        with condition:
            condition.wait(timeout=timeout)

    def cancel(self, job_id: str) -> dict:
        job = self.get_job(job_id)
        if not job:
            raise KeyError(job_id)
        if job["status"] in TERMINAL_STATUSES:
            return job
        self._set_status(job_id, "cancelling")
        self.append_event(job_id, {"type": "job_status", "data": {"status": "cancelling"}})
        with self._lock:
            callback = self._cancel_callbacks.get(job_id)
        if callback:
            callback()
        return self.get_job(job_id) or job

    def get_job(self, job_id: str) -> dict | None:
        return read_json(self._job_path(job_id), None)

    def get_active_job(self) -> dict | None:
        jobs = []
        for path in self.root.glob("*/job.json"):
            job = read_json(path, None)
            if job and job.get("status") in ACTIVE_STATUSES:
                jobs.append(job)
        jobs.sort(key=lambda item: item.get("created_at", ""), reverse=True)
        return jobs[0] if jobs else None

    def _set_status(self, job_id: str, status: str, **updates) -> None:
        lock = self._job_lock(job_id)
        with lock:
            job = self.get_job(job_id)
            if not job:
                raise KeyError(job_id)
            job["status"] = status
            job.update(updates)
            self._write_job(job)
        self._notify(job_id)

    def _mark_orphaned_jobs(self) -> None:
        for path in self.root.glob("*/job.json"):
            job = read_json(path, None)
            if not job or job.get("status") not in ACTIVE_STATUSES:
                continue
            job["status"] = "orphaned"
            job["finished_at"] = utc_now()
            job["error"] = "后端进程已重启，Agent 编排线程无法恢复；远程作业可能仍在运行。"
            atomic_write_json(path, job)

    def _write_job(self, job: dict) -> None:
        atomic_write_json(self._job_path(job["job_id"]), job)

    def _job_dir(self, job_id: str) -> Path:
        return self.root / job_id

    def _job_path(self, job_id: str) -> Path:
        return self._job_dir(job_id) / "job.json"

    def _events_path(self, job_id: str) -> Path:
        return self._job_dir(job_id) / "events.jsonl"

    def _job_lock(self, job_id: str) -> threading.RLock:
        with self._lock:
            return self._job_locks.setdefault(job_id, threading.RLock())

    def _condition(self, job_id: str) -> threading.Condition:
        with self._lock:
            return self._conditions.setdefault(job_id, threading.Condition())

    def _notify(self, job_id: str) -> None:
        condition = self._condition(job_id)
        with condition:
            condition.notify_all()
