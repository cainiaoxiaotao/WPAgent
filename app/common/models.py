"""核心数据模型 — Project / Case / Plan / Artifact / Job / RemoteJobRef。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


def _now() -> str:
    return datetime.now().isoformat()


# ── Project ──────────────────────────────────────────────────────────────────


@dataclass
class Project:
    project_id: str
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Project:
        return cls(
            project_id=d["project_id"],
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── Case ─────────────────────────────────────────────────────────────────────


@dataclass
class Case:
    case_id: str
    project_id: str
    status: str = "planning"
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "project_id": self.project_id,
            "status": self.status,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Case:
        return cls(
            case_id=d["case_id"],
            project_id=d["project_id"],
            status=d.get("status", "planning"),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── StageState ───────────────────────────────────────────────────────────────


@dataclass
class StageState:
    stage: str
    skill: str
    status: str = "pending"
    required_inputs: list[str] = field(default_factory=list)
    blocked_by: list[str] = field(default_factory=list)
    backend_chain: dict[str, str] | None = None
    backend_stages: list[dict[str, Any]] = field(default_factory=list)
    note: str | None = None
    started_at: str | None = None
    completed_at: str | None = None
    updated_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "stage": self.stage,
            "skill": self.skill,
            "status": self.status,
            "required_inputs": self.required_inputs,
            "blocked_by": self.blocked_by,
        }
        if self.backend_chain:
            d["backend_chain"] = self.backend_chain
        if self.backend_stages:
            d["backend_stages"] = self.backend_stages
        if self.note:
            d["note"] = self.note
        if self.started_at:
            d["started_at"] = self.started_at
        if self.completed_at:
            d["completed_at"] = self.completed_at
        if self.updated_at:
            d["updated_at"] = self.updated_at
        return d

    @classmethod
    def from_dict(cls, d: dict) -> StageState:
        return cls(
            stage=d["stage"],
            skill=d["skill"],
            status=d.get("status", "pending"),
            required_inputs=d.get("required_inputs", []),
            blocked_by=d.get("blocked_by", []),
            backend_chain=d.get("backend_chain"),
            backend_stages=d.get("backend_stages", []),
            note=d.get("note"),
            started_at=d.get("started_at"),
            completed_at=d.get("completed_at"),
            updated_at=d.get("updated_at"),
        )


# ── Plan ─────────────────────────────────────────────────────────────────────


@dataclass
class Plan:
    plan_id: str
    case_id: str
    project_id: str
    status: str = "active"
    current_stage: str | None = None
    stages: list[StageState] = field(default_factory=list)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "case_id": self.case_id,
            "project_id": self.project_id,
            "status": self.status,
            "current_stage": self.current_stage,
            "stages": [s.to_dict() for s in self.stages],
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Plan:
        stages = [StageState.from_dict(s) for s in d.get("stages", [])]
        return cls(
            plan_id=d["plan_id"],
            case_id=d["case_id"],
            project_id=d["project_id"],
            status=d.get("status", "active"),
            current_stage=d.get("current_stage"),
            stages=stages,
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── PlanStep ─────────────────────────────────────────────────────────────────


@dataclass
class PlanStep:
    step_id: str
    stage: str
    skill: str
    status: str = "pending"
    note: str | None = None
    started_at: str | None = None
    completed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "step_id": self.step_id,
            "stage": self.stage,
            "skill": self.skill,
            "status": self.status,
        }
        if self.note:
            d["note"] = self.note
        if self.started_at:
            d["started_at"] = self.started_at
        if self.completed_at:
            d["completed_at"] = self.completed_at
        return d

    @classmethod
    def from_dict(cls, d: dict) -> PlanStep:
        return cls(
            step_id=d["step_id"],
            stage=d["stage"],
            skill=d["skill"],
            status=d.get("status", "pending"),
            note=d.get("note"),
            started_at=d.get("started_at"),
            completed_at=d.get("completed_at"),
        )


# ── Artifact ─────────────────────────────────────────────────────────────────


@dataclass
class Artifact:
    artifact_id: str
    artifact_type: str
    case_id: str
    project_id: str
    path: str
    status: str = "registered"
    contract_version: str | None = None
    checksum: str | None = None
    provenance: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "artifact_id": self.artifact_id,
            "artifact_type": self.artifact_type,
            "case_id": self.case_id,
            "project_id": self.project_id,
            "path": self.path,
            "status": self.status,
            "provenance": self.provenance,
            "metadata": self.metadata,
            "created_at": self.created_at,
        }
        if self.contract_version:
            d["contract_version"] = self.contract_version
        if self.checksum:
            d["checksum"] = self.checksum
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Artifact:
        return cls(
            artifact_id=d["artifact_id"],
            artifact_type=d["artifact_type"],
            case_id=d["case_id"],
            project_id=d["project_id"],
            path=d["path"],
            status=d.get("status", "registered"),
            contract_version=d.get("contract_version"),
            checksum=d.get("checksum"),
            provenance=d.get("provenance", {}),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
        )


# ── Job & RemoteJobRef ───────────────────────────────────────────────────────


@dataclass
class RemoteJobRef:
    remote_id: str
    ssh_alias: str
    remote_dir: str
    status: str = "pending"
    created_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "remote_id": self.remote_id,
            "ssh_alias": self.ssh_alias,
            "remote_dir": self.remote_dir,
            "status": self.status,
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> RemoteJobRef:
        return cls(
            remote_id=d["remote_id"],
            ssh_alias=d["ssh_alias"],
            remote_dir=d["remote_dir"],
            status=d.get("status", "pending"),
            created_at=d.get("created_at", ""),
        )


@dataclass
class Job:
    job_id: str
    case_id: str
    project_id: str
    job_type: str
    status: str = "pending"
    remote_ref: RemoteJobRef | None = None
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "job_id": self.job_id,
            "case_id": self.case_id,
            "project_id": self.project_id,
            "job_type": self.job_type,
            "status": self.status,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }
        if self.remote_ref:
            d["remote_ref"] = self.remote_ref.to_dict()
        return d

    @classmethod
    def from_dict(cls, d: dict) -> Job:
        remote_ref = None
        if "remote_ref" in d and d["remote_ref"]:
            remote_ref = RemoteJobRef.from_dict(d["remote_ref"])
        return cls(
            job_id=d["job_id"],
            case_id=d["case_id"],
            project_id=d["project_id"],
            job_type=d["job_type"],
            status=d.get("status", "pending"),
            remote_ref=remote_ref,
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )
