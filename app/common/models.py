"""核心数据模型 — Project / Conversation / SimulationCase 等。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


def _now() -> str:
    return datetime.now().isoformat()


# ── Project ──────────────────────────────────────────────────────────────────


@dataclass
class Project:
    """项目级工作空间。

    Project 是最外层业务容器，一个 Project 下可以包含多个 Conversation。
    Project 本身只保存项目元信息和当前会话指针，不直接嵌入 Conversation、
    SimulationCase、WorkflowStep 或软件运行状态。
    """

    project_id: str
    name: str = ""
    description: str = ""
    active_conversation_id: str | None = None
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def __post_init__(self) -> None:
        if not self.name:
            self.name = self.project_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "project_id": self.project_id,
            "name": self.name,
            "description": self.description,
            "active_conversation_id": self.active_conversation_id,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Project:
        return cls(
            project_id=d["project_id"],
            name=d.get("name", ""),
            description=d.get("description", ""),
            active_conversation_id=d.get("active_conversation_id"),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── Conversation ─────────────────────────────────────────────────────────────


@dataclass
class Conversation:
    """项目下的一条对话线程。

    Conversation 只保存对话线程的索引信息、摘要和当前 SimulationCase 指针。
    消息正文、SimulationCase 内容和运行状态由后续模型分别维护。
    """

    conversation_id: str
    project_id: str
    title: str = ""
    summary: str = ""
    active_simulation_case_id: str | None = None
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def __post_init__(self) -> None:
        if not self.title:
            self.title = self.conversation_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "conversation_id": self.conversation_id,
            "project_id": self.project_id,
            "title": self.title,
            "summary": self.summary,
            "active_simulation_case_id": self.active_simulation_case_id,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Conversation:
        return cls(
            conversation_id=d["conversation_id"],
            project_id=d["project_id"],
            title=d.get("title", ""),
            summary=d.get("summary", ""),
            active_simulation_case_id=d.get("active_simulation_case_id"),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── Message ──────────────────────────────────────────────────────────────────


@dataclass
class Message:
    """Conversation 下的一条对话消息。"""

    content: str
    message_id: str
    project_id: str
    conversation_id: str
    role: str
    agent_run_id: str | None = None
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "content": self.content,
            "schema_version": self.schema_version,
            "message_id": self.message_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "role": self.role,
            "agent_run_id": self.agent_run_id,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Message:
        return cls(
            content=d.get("content", ""),
            message_id=d["message_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            role=d["role"],
            agent_run_id=d.get("agent_run_id"),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── SimulationCase ───────────────────────────────────────────────────────────


@dataclass
class SimulationCase:
    """一次明确的数值模拟业务任务。

    SimulationCase 只保存模拟任务的身份、目标、整体生命周期状态和当前
    WorkflowStep 指针。具体需求、配置、软件运行和产物由后续模型维护。
    """

    simulation_case_id: str
    project_id: str
    conversation_id: str
    title: str = ""
    objective: str = ""
    lifecycle_status: str = "planning"
    active_workflow_step_id: str | None = None
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def __post_init__(self) -> None:
        if not self.title:
            self.title = self.simulation_case_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "simulation_case_id": self.simulation_case_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "title": self.title,
            "objective": self.objective,
            "lifecycle_status": self.lifecycle_status,
            "active_workflow_step_id": self.active_workflow_step_id,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> SimulationCase:
        return cls(
            simulation_case_id=d["simulation_case_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            title=d.get("title", ""),
            objective=d.get("objective", ""),
            lifecycle_status=d.get("lifecycle_status", "planning"),
            active_workflow_step_id=d.get("active_workflow_step_id"),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── WorkflowStep ─────────────────────────────────────────────────────────────


@dataclass
class WorkflowStep:
    """SimulationCase 下的一个业务推进步骤。

    WorkflowStep 记录这一步做什么、使用哪些 skill、依赖哪些步骤和产物、
    当前生命周期状态以及执行起止时间。工具调用细节、软件运行和配置内容
    由 Trace、SoftwareRun、ConfigVersion 或 Artifact 维护。
    """

    workflow_step_id: str
    project_id: str
    conversation_id: str
    simulation_case_id: str
    order_index: int
    title: str = ""
    description: str = ""
    skill_refs: list[str] = field(default_factory=list)
    lifecycle_status: str = "pending"
    status_reason: str = ""
    depends_on_step_ids: list[str] = field(default_factory=list)
    input_artifact_ids: list[str] = field(default_factory=list)
    output_artifact_ids: list[str] = field(default_factory=list)
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    started_at: str | None = None
    completed_at: str | None = None

    def __post_init__(self) -> None:
        if not self.title:
            self.title = self.workflow_step_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "workflow_step_id": self.workflow_step_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "simulation_case_id": self.simulation_case_id,
            "order_index": self.order_index,
            "title": self.title,
            "description": self.description,
            "skill_refs": self.skill_refs,
            "lifecycle_status": self.lifecycle_status,
            "status_reason": self.status_reason,
            "depends_on_step_ids": self.depends_on_step_ids,
            "input_artifact_ids": self.input_artifact_ids,
            "output_artifact_ids": self.output_artifact_ids,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> WorkflowStep:
        return cls(
            workflow_step_id=d["workflow_step_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            simulation_case_id=d["simulation_case_id"],
            order_index=d["order_index"],
            title=d.get("title", ""),
            description=d.get("description", ""),
            skill_refs=d.get("skill_refs", []),
            lifecycle_status=d.get("lifecycle_status", "pending"),
            status_reason=d.get("status_reason", ""),
            depends_on_step_ids=d.get("depends_on_step_ids", []),
            input_artifact_ids=d.get("input_artifact_ids", []),
            output_artifact_ids=d.get("output_artifact_ids", []),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
            started_at=d.get("started_at"),
            completed_at=d.get("completed_at"),
        )


# ── SoftwareRun ──────────────────────────────────────────────────────────────


@dataclass
class SoftwareRun:
    """WorkflowStep 下的一次具体软件运行。

    SoftwareRun 只记录软件运行生命周期、归属关系、关联配置和产物。
    命令、退出码、远程执行环境等底层执行细节由 Trace、ExternalRef 或
    日志 Artifact 记录。
    """

    software_run_id: str
    project_id: str
    conversation_id: str
    simulation_case_id: str
    workflow_step_id: str
    software_name: str
    description: str = ""
    lifecycle_status: str = "pending"
    config_version_ids: list[str] = field(default_factory=list)
    input_artifact_ids: list[str] = field(default_factory=list)
    output_artifact_ids: list[str] = field(default_factory=list)
    log_artifact_ids: list[str] = field(default_factory=list)
    external_ref_ids: list[str] = field(default_factory=list)
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    started_at: str | None = None
    completed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "software_run_id": self.software_run_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "simulation_case_id": self.simulation_case_id,
            "workflow_step_id": self.workflow_step_id,
            "software_name": self.software_name,
            "description": self.description,
            "lifecycle_status": self.lifecycle_status,
            "config_version_ids": self.config_version_ids,
            "input_artifact_ids": self.input_artifact_ids,
            "output_artifact_ids": self.output_artifact_ids,
            "log_artifact_ids": self.log_artifact_ids,
            "external_ref_ids": self.external_ref_ids,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> SoftwareRun:
        return cls(
            software_run_id=d["software_run_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            simulation_case_id=d["simulation_case_id"],
            workflow_step_id=d["workflow_step_id"],
            software_name=d["software_name"],
            description=d.get("description", ""),
            lifecycle_status=d.get("lifecycle_status", "pending"),
            config_version_ids=d.get("config_version_ids", []),
            input_artifact_ids=d.get("input_artifact_ids", []),
            output_artifact_ids=d.get("output_artifact_ids", []),
            log_artifact_ids=d.get("log_artifact_ids", []),
            external_ref_ids=d.get("external_ref_ids", []),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
            started_at=d.get("started_at"),
            completed_at=d.get("completed_at"),
        )


# ── ConfigVersion ────────────────────────────────────────────────────────────


@dataclass
class ConfigVersion:
    """SimulationCase 下的一次配置版本快照。

    ConfigVersion 记录配置版本的身份、来源关系、校验状态以及关联的配置
    artifact。配置文件正文由 Artifact 保存，软件运行使用关系由 SoftwareRun
    的 config_version_ids 记录。
    """

    config_version_id: str
    project_id: str
    conversation_id: str
    simulation_case_id: str
    workflow_step_id: str
    config_type: str
    name: str = ""
    description: str = ""
    parent_config_version_id: str | None = None
    lifecycle_status: str = "draft"
    config_artifact_ids: list[str] = field(default_factory=list)
    validation_artifact_ids: list[str] = field(default_factory=list)
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def __post_init__(self) -> None:
        if not self.name:
            self.name = self.config_version_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "config_version_id": self.config_version_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "simulation_case_id": self.simulation_case_id,
            "workflow_step_id": self.workflow_step_id,
            "config_type": self.config_type,
            "name": self.name,
            "description": self.description,
            "parent_config_version_id": self.parent_config_version_id,
            "lifecycle_status": self.lifecycle_status,
            "config_artifact_ids": self.config_artifact_ids,
            "validation_artifact_ids": self.validation_artifact_ids,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> ConfigVersion:
        return cls(
            config_version_id=d["config_version_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            simulation_case_id=d["simulation_case_id"],
            workflow_step_id=d["workflow_step_id"],
            config_type=d["config_type"],
            name=d.get("name", ""),
            description=d.get("description", ""),
            parent_config_version_id=d.get("parent_config_version_id"),
            lifecycle_status=d.get("lifecycle_status", "draft"),
            config_artifact_ids=d.get("config_artifact_ids", []),
            validation_artifact_ids=d.get("validation_artifact_ids", []),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── RuntimeContext ───────────────────────────────────────────────────────────


@dataclass
class RuntimeContext:
    """一次 Agent 执行使用的运行时上下文快照。

    RuntimeContext 只集中保存当前运行需要使用的上下文指针和已激活能力。
    它不是生命周期事实来源，Project、Conversation、SimulationCase 和
    WorkflowStep 仍然分别维护自己的 active 指针和状态。
    """

    project_id: str
    conversation_id: str | None = None
    simulation_case_id: str | None = None
    workflow_step_id: str | None = None
    active_skill_names: list[str] = field(default_factory=list)
    active_tool_groups: list[str] = field(default_factory=list)
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "simulation_case_id": self.simulation_case_id,
            "workflow_step_id": self.workflow_step_id,
            "active_skill_names": self.active_skill_names,
            "active_tool_groups": self.active_tool_groups,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> RuntimeContext:
        return cls(
            project_id=d["project_id"],
            conversation_id=d.get("conversation_id"),
            simulation_case_id=d.get("simulation_case_id"),
            workflow_step_id=d.get("workflow_step_id"),
            active_skill_names=d.get("active_skill_names", []),
            active_tool_groups=d.get("active_tool_groups", []),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── AgentRun ─────────────────────────────────────────────────────────────────


@dataclass
class AgentRun:
    """一次用户消息、重试、恢复或调度触发的 Agent 后台运行。"""

    agent_run_id: str
    project_id: str
    conversation_id: str
    simulation_case_id: str | None = None
    workflow_step_id: str | None = None
    lifecycle_status: str = "running"
    trigger_type: str = "user_message"
    trace_id: str | None = None
    result_summary: str = ""
    error: dict[str, Any] | None = None
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    started_at: str | None = field(default_factory=_now)
    completed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "agent_run_id": self.agent_run_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "simulation_case_id": self.simulation_case_id,
            "workflow_step_id": self.workflow_step_id,
            "lifecycle_status": self.lifecycle_status,
            "trigger_type": self.trigger_type,
            "trace_id": self.trace_id,
            "result_summary": self.result_summary,
            "error": self.error,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> AgentRun:
        return cls(
            agent_run_id=d["agent_run_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            simulation_case_id=d.get("simulation_case_id"),
            workflow_step_id=d.get("workflow_step_id"),
            lifecycle_status=d.get("lifecycle_status", "running"),
            trigger_type=d.get("trigger_type", "user_message"),
            trace_id=d.get("trace_id"),
            result_summary=d.get("result_summary", ""),
            error=d.get("error"),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
            started_at=d.get("started_at"),
            completed_at=d.get("completed_at"),
        )


# ── Trace ────────────────────────────────────────────────────────────────────


@dataclass
class Trace:
    """一次 AgentRun 的详细轨迹索引。

    Trace 本体只保存轨迹归属关系。详细 LLM 调用、tool 调用、skill 加载、
    运行时事件等写入同一 Trace 目录下的 events.jsonl。
    """

    trace_id: str
    project_id: str
    conversation_id: str
    agent_run_id: str
    simulation_case_id: str | None = None
    workflow_step_id: str | None = None
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "trace_id": self.trace_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "agent_run_id": self.agent_run_id,
            "simulation_case_id": self.simulation_case_id,
            "workflow_step_id": self.workflow_step_id,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Trace:
        return cls(
            trace_id=d["trace_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            agent_run_id=d["agent_run_id"],
            simulation_case_id=d.get("simulation_case_id"),
            workflow_step_id=d.get("workflow_step_id"),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


@dataclass
class TraceEvent:
    """Trace 事件流中的一条事件。"""

    event_id: str
    sequence: int
    timestamp: str
    event_type: str
    source: str
    payload: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "event_id": self.event_id,
            "sequence": self.sequence,
            "timestamp": self.timestamp,
            "event_type": self.event_type,
            "source": self.source,
            "payload": self.payload,
        }

    @classmethod
    def from_dict(cls, d: dict) -> TraceEvent:
        return cls(
            event_id=d["event_id"],
            sequence=d["sequence"],
            timestamp=d["timestamp"],
            event_type=d["event_type"],
            source=d["source"],
            payload=d.get("payload", {}),
        )


# ── DownloadRun ──────────────────────────────────────────────────────────────


@dataclass
class DownloadRun:
    """SimulationCase 下的一次数据下载任务记录。

    DownloadRun 记录下载任务本身的来源、状态、关联产物和时间。
    下载得到的数据由 Artifact 登记，外部系统对象由 ExternalRef 记录。
    """

    download_run_id: str
    project_id: str
    conversation_id: str
    simulation_case_id: str
    workflow_step_id: str | None = None
    source_type: str = ""
    source: dict[str, Any] = field(default_factory=dict)
    description: str = ""
    lifecycle_status: str = "pending"
    output_artifact_ids: list[str] = field(default_factory=list)
    external_ref_ids: list[str] = field(default_factory=list)
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    started_at: str | None = None
    completed_at: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "download_run_id": self.download_run_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "simulation_case_id": self.simulation_case_id,
            "workflow_step_id": self.workflow_step_id,
            "source_type": self.source_type,
            "source": self.source,
            "description": self.description,
            "lifecycle_status": self.lifecycle_status,
            "output_artifact_ids": self.output_artifact_ids,
            "external_ref_ids": self.external_ref_ids,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "started_at": self.started_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> DownloadRun:
        return cls(
            download_run_id=d["download_run_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            simulation_case_id=d["simulation_case_id"],
            workflow_step_id=d.get("workflow_step_id"),
            source_type=d.get("source_type", ""),
            source=d.get("source", {}),
            description=d.get("description", ""),
            lifecycle_status=d.get("lifecycle_status", "pending"),
            output_artifact_ids=d.get("output_artifact_ids", []),
            external_ref_ids=d.get("external_ref_ids", []),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
            started_at=d.get("started_at"),
            completed_at=d.get("completed_at"),
        )


# ── ExternalRef ──────────────────────────────────────────────────────────────


@dataclass
class ExternalRef:
    """SimulationCase 下的外部系统对象引用。

    ExternalRef 只记录外部对象的引用信息，例如 Slurm 作业、远程路径、
    API 请求、下载订单或第三方系统对象。具体生命周期由对应模型或
    TraceEvent 记录。
    """

    external_ref_id: str
    project_id: str
    conversation_id: str
    simulation_case_id: str
    ref_type: str = ""
    provider: str = ""
    external_id: str | None = None
    uri: str | None = None
    description: str = ""
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "external_ref_id": self.external_ref_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "simulation_case_id": self.simulation_case_id,
            "ref_type": self.ref_type,
            "provider": self.provider,
            "external_id": self.external_id,
            "uri": self.uri,
            "description": self.description,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> ExternalRef:
        return cls(
            external_ref_id=d["external_ref_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            simulation_case_id=d["simulation_case_id"],
            ref_type=d.get("ref_type", ""),
            provider=d.get("provider", ""),
            external_id=d.get("external_id"),
            uri=d.get("uri"),
            description=d.get("description", ""),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )


# ── Artifact ─────────────────────────────────────────────────────────────────


@dataclass
class Artifact:
    artifact_id: str
    project_id: str
    conversation_id: str
    simulation_case_id: str
    name: str = ""
    description: str = ""
    artifact_type: str = ""
    workflow_step_id: str | None = None
    locations: list[dict[str, Any]] = field(default_factory=list)
    lifecycle_status: str = "registered"
    source: dict[str, Any] = field(default_factory=dict)
    schema_version: int = 1
    metadata: dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)

    def __post_init__(self) -> None:
        if not self.name:
            self.name = self.artifact_id

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "artifact_id": self.artifact_id,
            "project_id": self.project_id,
            "conversation_id": self.conversation_id,
            "simulation_case_id": self.simulation_case_id,
            "workflow_step_id": self.workflow_step_id,
            "name": self.name,
            "description": self.description,
            "artifact_type": self.artifact_type,
            "locations": self.locations,
            "lifecycle_status": self.lifecycle_status,
            "source": self.source,
            "metadata": self.metadata,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> Artifact:
        return cls(
            artifact_id=d["artifact_id"],
            project_id=d["project_id"],
            conversation_id=d["conversation_id"],
            simulation_case_id=d["simulation_case_id"],
            workflow_step_id=d.get("workflow_step_id"),
            name=d.get("name", ""),
            description=d.get("description", ""),
            artifact_type=d.get("artifact_type", ""),
            locations=d.get("locations", []),
            lifecycle_status=d.get("lifecycle_status", "registered"),
            source=d.get("source", {}),
            schema_version=d.get("schema_version", 1),
            metadata=d.get("metadata", {}),
            created_at=d.get("created_at", ""),
            updated_at=d.get("updated_at", ""),
        )
