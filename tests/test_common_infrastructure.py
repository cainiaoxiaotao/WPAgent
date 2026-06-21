"""Phase 1 公共基础设施测试。

测试数据写入临时目录，不污染真实 data/projects。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.common.state import StateManager, PathEscapeError
from app.common.project import ProjectManager
from app.common.case import CaseManager
from app.common.artifact import ArtifactManager
from app.common.plan import PlanManager
from app.common.job import JobManager
from app.common.remote import RemoteManager
from app.common.event_bus import EventBus
from app.common.models import (
    Project,
    Case,
    Plan,
    StageState,
    Artifact,
    Job,
    RemoteJobRef,
)


# ── Fixture ──────────────────────────────────────────────────────────────────


@pytest.fixture
def tmp_root(tmp_path: Path) -> Path:
    """将 StateManager 的 projects 根目录指向临时目录。"""
    root = tmp_path / "projects"
    root.mkdir()
    StateManager._projects_root = root
    yield root
    StateManager._projects_root = None


# ── 1. 创建 Project ──────────────────────────────────────────────────────────


class TestProject:
    def test_create_project(self, tmp_root: Path):
        p = ProjectManager.create_project("test_project", {"user": "test"})
        assert p.project_id == "test_project"
        assert p.metadata["user"] == "test"

        # 验证文件实际写入
        state_file = tmp_root / "test_project" / "state.json"
        assert state_file.exists()
        data = json.loads(state_file.read_text())
        assert data["project_id"] == "test_project"

    def test_create_existing_project_returns_same(self, tmp_root: Path):
        p1 = ProjectManager.create_project("dup")
        p2 = ProjectManager.create_project("dup")
        assert p1.project_id == p2.project_id

    def test_get_project(self, tmp_root: Path):
        ProjectManager.create_project("p1")
        p = ProjectManager.get_project("p1")
        assert p is not None
        assert p.project_id == "p1"

    def test_get_nonexistent_project(self, tmp_root: Path):
        assert ProjectManager.get_project("nonexistent") is None

    def test_list_projects(self, tmp_root: Path):
        ProjectManager.create_project("a")
        ProjectManager.create_project("b")
        projects = ProjectManager.list_projects()
        assert "a" in projects
        assert "b" in projects

    def test_get_project_root(self, tmp_root: Path):
        ProjectManager.create_project("p1")
        root = ProjectManager.get_project_root("p1")
        assert root.name == "p1"
        assert root.parent == tmp_root


# ── 2. 创建 Case ─────────────────────────────────────────────────────────────


class TestCase:
    def test_create_case(self, tmp_root: Path):
        ProjectManager.create_project("proj")
        c = CaseManager.create_case("proj", "case_001", {"region": "chengdu"})
        assert c.case_id == "case_001"
        assert c.project_id == "proj"

    def test_case_directory_structure(self, tmp_root: Path):
        ProjectManager.create_project("proj")
        CaseManager.create_case("proj", "c1")

        case_root = tmp_root / "proj" / "cases" / "c1"
        assert case_root.is_dir()

        expected = {
            "state.json", "artifacts", "plans", "jobs", "logs",
            "wrf", "palm", "validation", "diagnosis", "reports",
        }
        actual = {p.name for p in case_root.iterdir()}
        for name in expected:
            assert name in actual, f"缺少 case 子目录: {name}"

    def test_get_case(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        c = CaseManager.get_case("p", "c1")
        assert c is not None
        assert c.case_id == "c1"
        assert c.status == "planning"

    def test_get_nonexistent_case(self, tmp_root: Path):
        ProjectManager.create_project("p")
        assert CaseManager.get_case("p", "nonexistent") is None

    def test_list_cases(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "a")
        CaseManager.create_case("p", "b")
        cases = CaseManager.list_cases("p")
        assert "a" in cases
        assert "b" in cases

    def test_update_case_state(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        updated = CaseManager.update_case_state("p", "c1", {"status": "running"})
        assert updated is not None
        assert updated.status == "running"

        # 验证持久化
        c = CaseManager.get_case("p", "c1")
        assert c is not None
        assert c.status == "running"

    def test_get_case_root(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        root = CaseManager.get_case_root("p", "c1")
        assert root.name == "c1"
        assert root.parent == tmp_root / "p" / "cases"


# ── 3. Artifact ──────────────────────────────────────────────────────────────


class TestArtifact:
    def test_register_artifact(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")

        art = Artifact(
            artifact_id="wrf_out_v1",
            artifact_type="wrf_run_output",
            case_id="c1",
            project_id="p",
            path=str(tmp_root / "p" / "cases" / "c1" / "wrf" / "out.nc"),
            contract_version="wrf_output_contract_v1",
        )
        ArtifactManager.register_artifact("p", "c1", art)

        registry = tmp_root / "p" / "cases" / "c1" / "artifacts" / "registry.json"
        assert registry.exists()

    def test_get_artifact(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")

        art = Artifact(artifact_id="a1", artifact_type="wrf_run_output",
                       case_id="c1", project_id="p",
                       path="/tmp/test.nc")
        ArtifactManager.register_artifact("p", "c1", art)

        loaded = ArtifactManager.get_artifact("p", "c1", "a1")
        assert loaded is not None
        assert loaded.artifact_id == "a1"
        assert loaded.artifact_type == "wrf_run_output"

    def test_list_artifacts_by_type(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")

        ArtifactManager.register_artifact("p", "c1", Artifact(
            artifact_id="a1", artifact_type="wrf_run_output",
            case_id="c1", project_id="p", path="/tmp/1.nc"))
        ArtifactManager.register_artifact("p", "c1", Artifact(
            artifact_id="a2", artifact_type="palm_run_output",
            case_id="c1", project_id="p", path="/tmp/2.nc"))

        wrf_arts = ArtifactManager.list_artifacts("p", "c1", artifact_type="wrf_run_output")
        assert len(wrf_arts) == 1
        assert wrf_arts[0].artifact_id == "a1"

        all_arts = ArtifactManager.list_artifacts("p", "c1")
        assert len(all_arts) == 2

    def test_verify_nonexistent_artifact(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        result = ArtifactManager.verify_artifact("p", "c1", "nope")
        assert result["verified"] is False
        assert result["reason"] == "artifact_not_found"

    def test_verify_artifact_outside_case_root(self, tmp_root: Path):
        """artifact 路径在 case root 之外应拒绝。"""
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")

        outside_path = str(tmp_root / "outside.txt")
        art = Artifact(
            artifact_id="bad", artifact_type="wrf_run_output",
            case_id="c1", project_id="p", path=outside_path,
        )
        ArtifactManager.register_artifact("p", "c1", art)
        result = ArtifactManager.verify_artifact("p", "c1", "bad")
        assert result["verified"] is False
        assert result["reason"] == "artifact_path_outside_case_root"

    def test_verify_artifact_inside_case_root(self, tmp_root: Path):
        """artifact 路径在 case root 内应正常验证。"""
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")

        inside_path = str(tmp_root / "p" / "cases" / "c1" / "wrf" / "out.nc")
        Path(inside_path).parent.mkdir(parents=True, exist_ok=True)
        Path(inside_path).touch()

        art = Artifact(
            artifact_id="good", artifact_type="wrf_run_output",
            case_id="c1", project_id="p", path=inside_path,
        )
        ArtifactManager.register_artifact("p", "c1", art)
        result = ArtifactManager.verify_artifact("p", "c1", "good")
        assert result["verified"] is True


# ── 4. Plan ──────────────────────────────────────────────────────────────────


class TestPlan:
    def test_create_plan(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        plan = Plan(plan_id="plan_001", case_id="c1", project_id="p")
        PlanManager.create_plan("p", "c1", plan)

        plan_file = tmp_root / "p" / "cases" / "c1" / "plans" / "plan_001.json"
        assert plan_file.exists()

    def test_get_plan(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        plan = Plan(plan_id="plan_001", case_id="c1", project_id="p",
                    stages=[StageState(stage="data_prep", skill="data-preparation")])
        PlanManager.create_plan("p", "c1", plan)

        loaded = PlanManager.get_plan("p", "c1", "plan_001")
        assert loaded is not None
        assert loaded.plan_id == "plan_001"
        assert len(loaded.stages) == 1

    def test_update_step_status(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        plan = Plan(plan_id="plan_001", case_id="c1", project_id="p",
                    stages=[StageState(stage="data_prep", skill="data-preparation")])
        PlanManager.create_plan("p", "c1", plan)

        PlanManager.update_step_status("p", "c1", "plan_001", "data_prep",
                                       "completed", note="done")
        loaded = PlanManager.get_plan("p", "c1", "plan_001")
        assert loaded is not None
        assert loaded.stages[0].status == "completed"
        assert loaded.stages[0].note == "done"

    def test_step_started_at_persists(self, tmp_root: Path):
        """步骤设为 running 后 started_at 应持久化。"""
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        plan = Plan(plan_id="plan_001", case_id="c1", project_id="p",
                    stages=[StageState(stage="data_prep", skill="data-preparation")])
        PlanManager.create_plan("p", "c1", plan)

        PlanManager.update_step_status("p", "c1", "plan_001", "data_prep", "running")
        loaded = PlanManager.get_plan("p", "c1", "plan_001")
        assert loaded is not None
        assert loaded.stages[0].status == "running"
        assert loaded.stages[0].started_at is not None

    def test_step_completed_at_persists(self, tmp_root: Path):
        """步骤完成后 started_at 和 completed_at 都应持久化。"""
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        plan = Plan(plan_id="plan_001", case_id="c1", project_id="p",
                    stages=[StageState(stage="data_prep", skill="data-preparation")])
        PlanManager.create_plan("p", "c1", plan)

        PlanManager.update_step_status("p", "c1", "plan_001", "data_prep", "running")
        PlanManager.update_step_status("p", "c1", "plan_001", "data_prep", "completed", note="done")
        loaded = PlanManager.get_plan("p", "c1", "plan_001")
        assert loaded is not None
        assert loaded.stages[0].status == "completed"
        assert loaded.stages[0].started_at is not None
        assert loaded.stages[0].completed_at is not None

    def test_get_active_plan(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")

        PlanManager.create_plan("p", "c1", Plan(
            plan_id="old", case_id="c1", project_id="p", status="completed"))
        PlanManager.create_plan("p", "c1", Plan(
            plan_id="active_plan", case_id="c1", project_id="p", status="active"))

        active = PlanManager.get_active_plan("p", "c1")
        assert active is not None
        assert active.plan_id == "active_plan"

    def test_list_plans(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        PlanManager.create_plan("p", "c1", Plan(plan_id="p1", case_id="c1", project_id="p"))
        PlanManager.create_plan("p", "c1", Plan(plan_id="p2", case_id="c1", project_id="p"))
        plans = PlanManager.list_plans("p", "c1")
        assert "p1" in plans
        assert "p2" in plans


# ── 5. Job ───────────────────────────────────────────────────────────────────


class TestJob:
    def test_create_job(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        job = Job(job_id="job_001", case_id="c1", project_id="p", job_type="wrf")
        JobManager.create_job("p", "c1", job)

        registry = tmp_root / "p" / "cases" / "c1" / "jobs" / "registry.json"
        assert registry.exists()

    def test_get_job(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        JobManager.create_job("p", "c1", Job(
            job_id="j1", case_id="c1", project_id="p", job_type="wrf"))
        loaded = JobManager.get_job("p", "c1", "j1")
        assert loaded is not None
        assert loaded.job_id == "j1"
        assert loaded.job_type == "wrf"

    def test_update_job_status(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        JobManager.create_job("p", "c1", Job(
            job_id="j1", case_id="c1", project_id="p", job_type="wrf"))

        updated = JobManager.update_job_status("p", "c1", "j1", "running",
                                                updates={"metadata": {"pid": 12345}})
        assert updated is not None
        assert updated.status == "running"

        loaded = JobManager.get_job("p", "c1", "j1")
        assert loaded is not None
        assert loaded.status == "running"

    def test_list_jobs_by_status(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        JobManager.create_job("p", "c1", Job(job_id="j1", case_id="c1", project_id="p", job_type="wrf", status="pending"))
        JobManager.create_job("p", "c1", Job(job_id="j2", case_id="c1", project_id="p", job_type="palm", status="running"))

        pending = JobManager.list_jobs("p", "c1", status="pending")
        assert len(pending) == 1
        assert pending[0].job_id == "j1"

    def test_job_with_remote_ref(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        ref = RemoteJobRef(remote_id="r1", ssh_alias="wrf-server", remote_dir="/home/run")
        job = Job(job_id="j1", case_id="c1", project_id="p", job_type="wrf",
                  remote_ref=ref, status="submitted")
        JobManager.create_job("p", "c1", job)

        loaded = JobManager.get_job("p", "c1", "j1")
        assert loaded is not None
        assert loaded.remote_ref is not None
        assert loaded.remote_ref.ssh_alias == "wrf-server"


# ── 6. EventBus ──────────────────────────────────────────────────────────────


class TestEventBus:
    def test_emit_event(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")

        EventBus.emit("wrf_job_started", {"job_id": "j1"},
                      project_id="p", case_id="c1")

        events = EventBus.list_events(project_id="p", case_id="c1")
        assert len(events) == 1
        assert events[0]["event_type"] == "wrf_job_started"
        assert events[0]["payload"]["job_id"] == "j1"

    def test_list_events_multiple(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        EventBus.emit("a", {}, project_id="p", case_id="c1")
        EventBus.emit("b", {}, project_id="p", case_id="c1")
        assert len(EventBus.list_events(project_id="p", case_id="c1")) == 2

    def test_events_jsonl_format(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        EventBus.emit("test", {"key": "val"}, project_id="p", case_id="c1")

        events_file = tmp_root / "p" / "cases" / "c1" / "logs" / "events.jsonl"
        assert events_file.exists()
        lines = events_file.read_text().strip().split("\n")
        assert len(lines) == 1
        parsed = json.loads(lines[0])
        assert parsed["event_type"] == "test"


# ── 7. RemoteManager ─────────────────────────────────────────────────────────


class TestRemote:
    def test_build_remote_ref(self):
        ref = RemoteManager.build_remote_job_ref("r1", "wrf-server", "/home/run")
        assert ref.remote_id == "r1"
        assert ref.ssh_alias == "wrf-server"

    def test_validate_remote_ref_valid(self):
        ref = RemoteJobRef(remote_id="r1", ssh_alias="s", remote_dir="/d")
        result = RemoteManager.validate_remote_ref(ref)
        assert result["valid"] is True

    def test_validate_remote_ref_invalid(self):
        ref = RemoteJobRef(remote_id="", ssh_alias="", remote_dir="")
        result = RemoteManager.validate_remote_ref(ref)
        assert result["valid"] is False
        assert len(result["errors"]) == 3

    def test_serialize_deserialize(self):
        ref = RemoteJobRef(remote_id="r1", ssh_alias="s", remote_dir="/d")
        data = RemoteManager.serialize_remote_ref(ref)
        restored = RemoteManager.deserialize_remote_ref(data)
        assert restored.remote_id == "r1"
        assert restored.ssh_alias == "s"


# ── 8. 路径逃逸拒绝 ─────────────────────────────────────────────────────────


class TestPathEscape:
    def test_project_id_path_traversal(self, tmp_root: Path):
        """project_id 包含 ../ 应被拒绝。"""
        with pytest.raises(PathEscapeError):
            ProjectManager.create_project("../etc/passwd")

    def test_case_id_path_traversal(self, tmp_root: Path):
        ProjectManager.create_project("p")
        with pytest.raises(PathEscapeError):
            CaseManager.create_case("p", "../../../evil")

    def test_deeply_nested_escape(self, tmp_root: Path):
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        with pytest.raises(PathEscapeError):
            StateManager._resolve("p", "cases", "c1", "..", "..", "..", "..", "etc")

    def test_prefix_matching_escape(self, tmp_root: Path):
        """../projects_evil 应被拒绝（前缀匹配绕过）。"""
        with pytest.raises(PathEscapeError):
            StateManager._resolve("..", "projects_evil", "x.json")

    def test_absolute_path_escape(self, tmp_root: Path):
        """绝对路径不在 projects 根下应被拒绝。"""
        with pytest.raises(PathEscapeError):
            StateManager._resolve("p", "cases", "c1", "/etc/passwd")

    def test_normal_path_allowed(self, tmp_root: Path):
        """正常路径不应抛出异常。"""
        ProjectManager.create_project("p")
        CaseManager.create_case("p", "c1")
        path = StateManager._resolve("p", "cases", "c1")
        assert path.exists()


# ── 9. Models serialization ─────────────────────────────────────────────────


class TestModels:
    def test_project_roundtrip(self):
        p = Project(project_id="p1", metadata={"key": "val"})
        d = p.to_dict()
        restored = Project.from_dict(d)
        assert restored.project_id == "p1"
        assert restored.metadata["key"] == "val"

    def test_case_roundtrip(self):
        c = Case(case_id="c1", project_id="p1", status="running")
        d = c.to_dict()
        restored = Case.from_dict(d)
        assert restored.case_id == "c1"
        assert restored.status == "running"

    def test_artifact_roundtrip(self):
        a = Artifact(
            artifact_id="a1", artifact_type="wrf_out",
            case_id="c1", project_id="p1",
            path="/tmp/test.nc",
            provenance={"source": "wrf_run_001"},
        )
        d = a.to_dict()
        restored = Artifact.from_dict(d)
        assert restored.artifact_id == "a1"
        assert restored.provenance["source"] == "wrf_run_001"

    def test_job_with_remote_roundtrip(self):
        ref = RemoteJobRef(remote_id="r1", ssh_alias="s", remote_dir="/d")
        j = Job(job_id="j1", case_id="c1", project_id="p1", job_type="wrf",
                remote_ref=ref)
        d = j.to_dict()
        restored = Job.from_dict(d)
        assert restored.job_id == "j1"
        assert restored.remote_ref is not None
        assert restored.remote_ref.ssh_alias == "s"

    def test_plan_with_stages_roundtrip(self):
        s = StageState(stage="data_prep", skill="data-preparation", status="completed")
        p = Plan(plan_id="plan1", case_id="c1", project_id="p1",
                 stages=[s])
        d = p.to_dict()
        restored = Plan.from_dict(d)
        assert restored.plan_id == "plan1"
        assert len(restored.stages) == 1
        assert restored.stages[0].status == "completed"
