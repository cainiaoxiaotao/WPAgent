import threading
import time

from fastapi.testclient import TestClient

from agent import server
from agent.jobs import JobManager


def test_job_api_creates_and_replays_events(monkeypatch, tmp_path):
    manager = JobManager(tmp_path / "jobs")
    release = threading.Event()

    def fake_create(message, project_id):
        def runner(emit, register_cancel):
            emit({"type": "thinking", "data": {"text": message}})
            release.wait(timeout=1)
            emit({"type": "response", "data": {"text": "done"}})

        return manager.create_job(message, project_id, runner)

    monkeypatch.setattr(server, "_job_manager", manager)
    monkeypatch.setattr(server, "_create_agent_job", fake_create)
    client = TestClient(server.app)

    created = client.post("/api/jobs", json={"message": "hello", "project_id": "project-a"})
    assert created.status_code == 200
    job_id = created.json()["job"]["job_id"]

    release.set()
    deadline = time.time() + 2
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()["job"]
        if job["status"] == "completed":
            break
        time.sleep(0.01)
    assert job["status"] == "completed"

    response = client.get(f"/api/jobs/{job_id}/events?after=0")
    assert response.status_code == 200
    assert "event: thinking" in response.text
    assert "event: response" in response.text
    assert "event: job_status" in response.text
