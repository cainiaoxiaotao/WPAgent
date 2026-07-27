"""公共基础设施层 — 组合式服务，非继承体系。

所有 Manager 通过组合 StateManager 实现持久化，
不依赖 LLM、SSH、WRF、PALM 等外部系统。
"""

from app.common.state import StateManager, PathEscapeError
from app.common.project import ProjectManager
from app.common.conversation import ConversationManager
from app.common.message import MessageManager
from app.common.simulation_case import SimulationCaseManager
from app.common.workflow_step import WorkflowStepManager
from app.common.software_run import SoftwareRunManager
from app.common.config_version import ConfigVersionManager
from app.common.agent_run import AgentRunManager
from app.common.trace import TraceManager
from app.common.download_run import DownloadRunManager
from app.common.external_ref import ExternalRefManager
from app.common.context import RuntimeContextManager
from app.common.artifact import ArtifactManager

# 数据模型
from app.common.models import (
    Project,
    Conversation,
    Message,
    SimulationCase,
    WorkflowStep,
    SoftwareRun,
    ConfigVersion,
    RuntimeContext,
    AgentRun,
    Trace,
    TraceEvent,
    DownloadRun,
    ExternalRef,
    Artifact,
)

__all__ = [
    # Managers
    "StateManager",
    "ProjectManager",
    "ConversationManager",
    "MessageManager",
    "SimulationCaseManager",
    "WorkflowStepManager",
    "SoftwareRunManager",
    "ConfigVersionManager",
    "AgentRunManager",
    "TraceManager",
    "DownloadRunManager",
    "ExternalRefManager",
    "RuntimeContextManager",
    "ArtifactManager",
    # Models
    "Project",
    "Conversation",
    "Message",
    "SimulationCase",
    "WorkflowStep",
    "SoftwareRun",
    "ConfigVersion",
    "RuntimeContext",
    "AgentRun",
    "Trace",
    "TraceEvent",
    "DownloadRun",
    "ExternalRef",
    "Artifact",
    # Exceptions
    "PathEscapeError",
]
