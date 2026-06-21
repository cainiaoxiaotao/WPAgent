"""公共基础设施层 — 组合式服务，非继承体系。

所有 Manager 通过组合 StateManager 实现持久化，
不依赖 LLM、SSH、WRF、PALM 等外部系统。
"""

from app.common.state import StateManager, PathEscapeError
from app.common.project import ProjectManager
from app.common.case import CaseManager
from app.common.context import RuntimeContextManager
from app.common.artifact import ArtifactManager
from app.common.plan import PlanManager
from app.common.job import JobManager
from app.common.remote import RemoteManager
from app.common.event_bus import EventBus

# 数据模型
from app.common.models import (
    Project,
    Case,
    StageState,
    Plan,
    PlanStep,
    Artifact,
    Job,
    RemoteJobRef,
)

__all__ = [
    # Managers
    "StateManager",
    "ProjectManager",
    "CaseManager",
    "RuntimeContextManager",
    "ArtifactManager",
    "PlanManager",
    "JobManager",
    "RemoteManager",
    "EventBus",
    # Models
    "Project",
    "Case",
    "StageState",
    "Plan",
    "PlanStep",
    "Artifact",
    "Job",
    "RemoteJobRef",
    # Exceptions
    "PathEscapeError",
]
