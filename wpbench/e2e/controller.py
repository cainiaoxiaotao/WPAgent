from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


E2E_ROOT = Path(__file__).resolve().parent
STATE_PATH = E2E_ROOT / "queue_state.json"


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat()


def read_state() -> dict[str, Any]:
    return json.loads(STATE_PATH.read_text(encoding="utf-8"))


def write_state(state: dict[str, Any]) -> None:
    state["updated_at"] = now()
    temporary = STATE_PATH.with_suffix(".json.tmp")
    temporary.write_text(
        json.dumps(state, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    temporary.replace(STATE_PATH)


def process_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if os.name == "nt":
        result = subprocess.run(
            ["tasklist", "/FI", f"PID eq {int(pid)}", "/FO", "CSV", "/NH"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        return result.returncode == 0 and str(int(pid)) in result.stdout
    try:
        import psutil

        return psutil.pid_exists(int(pid)) and psutil.Process(int(pid)).is_running()
    except ImportError:
        try:
            os.kill(int(pid), 0)
            return True
        except (OSError, SystemError):
            return False


def reconcile(state: dict[str, Any]) -> bool:
    changed = False
    for job in state["jobs"]:
        if job["status"] != "running":
            continue
        run_directory = E2E_ROOT / job["run_directory"]
        result_path = run_directory / "worker_result.json"
        if result_path.is_file():
            result = json.loads(result_path.read_text(encoding="utf-8"))
            job["status"] = result.get("status", "infrastructure_error")
            job["finished_at"] = result.get("finished_at", now())
            job["failure_reason"] = result.get("failure_reason")
            job["result_path"] = str(result_path.relative_to(E2E_ROOT)).replace("\\", "/")
            changed = True
        elif not process_alive(job.get("pid")):
            job["status"] = "infrastructure_error"
            job["finished_at"] = now()
            job["failure_reason"] = "worker_process_disappeared_without_result"
            changed = True
    return changed


def start_next(state: dict[str, Any]) -> dict[str, Any] | None:
    if any(job["status"] == "running" for job in state["jobs"]):
        return None
    job = next((item for item in state["jobs"] if item["status"] == "pending"), None)
    if job is None:
        return None
    run_directory = (E2E_ROOT / job["run_directory"]).resolve()
    run_directory.mkdir(parents=True, exist_ok=True)
    worker_arguments = [
        str(E2E_ROOT / "worker.py"),
        "--job-id",
        job["job_id"],
        "--case-id",
        job["case_id"],
        "--agent",
        job["agent"],
        "--run-directory",
        str(run_directory),
    ]
    if os.name == "nt":
        quote = lambda value: "'" + str(value).replace("'", "''") + "'"
        ps_arguments = ",".join(quote(value) for value in worker_arguments)
        powershell = (
            "$env:PYTHONUTF8='1'; "
            f"$p=Start-Process -FilePath {quote(sys.executable)} "
            f"-ArgumentList @({ps_arguments}) "
            f"-WorkingDirectory {quote(E2E_ROOT.parents[1])} "
            "-WindowStyle Hidden -PassThru; $p.Id"
        )
        launched = subprocess.run(
            ["powershell", "-NoProfile", "-Command", powershell],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if launched.returncode != 0:
            raise RuntimeError(f"Start-Process failed: {launched.stderr.strip()}")
        pid = int(launched.stdout.strip().splitlines()[-1])
    else:
        stdout = (run_directory / "worker_stdout.log").open("a", encoding="utf-8")
        stderr = (run_directory / "worker_stderr.log").open("a", encoding="utf-8")
        process = subprocess.Popen(
            [sys.executable, *worker_arguments],
            cwd=E2E_ROOT.parents[1],
            stdout=stdout,
            stderr=stderr,
            stdin=subprocess.DEVNULL,
            close_fds=True,
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        stdout.close()
        stderr.close()
        pid = process.pid
    job["status"] = "running"
    job["pid"] = pid
    job["started_at"] = now()
    return job


def summary(state: dict[str, Any]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    for job in state["jobs"]:
        counts[job["status"]] = counts.get(job["status"], 0) + 1
    return {
        "queue_id": state["queue_id"],
        "counts": counts,
        "jobs": [
            {
                "job_id": job["job_id"],
                "case_id": job["case_id"],
                "agent": job["agent"],
                "status": job["status"],
                "pid": job.get("pid"),
                "failure_reason": job.get("failure_reason"),
            }
            for job in state["jobs"]
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("status", "check", "start-next", "advance"))
    args = parser.parse_args()
    state = read_state()
    changed = reconcile(state)
    started = None
    if args.action in {"start-next", "advance"}:
        started = start_next(state)
        changed = changed or started is not None
    if changed:
        write_state(state)
    result = summary(state)
    if started:
        result["started"] = started["job_id"]
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
