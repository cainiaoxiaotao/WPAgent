"""SimulationIntentRouter 数据模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class IntentType(str, Enum):
    """预定义的意图类型。"""

    GENERAL_CHAT = "general_chat"
    PROJECT_EXPLANATION = "project_explanation"
    WRF_SIMULATION = "wrf_simulation"
    PALM_SIMULATION = "palm_simulation"
    WRF_TO_PALM_SIMULATION = "wrf_to_palm_simulation"
    DATA_PREPARATION = "data_preparation"
    WRF_DIAGNOSIS = "wrf_diagnosis"
    PALM_DIAGNOSIS = "palm_diagnosis"
    VISUALIZATION = "visualization"
    KNOWLEDGE_MANAGEMENT = "knowledge_management"
    EVOLUTION_MANAGEMENT = "evolution_management"
    CODE_DEVELOPMENT = "code_development"


class StageType(str, Enum):
    """任务阶段类型。"""

    IDLE = "idle"
    PLANNING = "planning"
    EXECUTING = "executing"
    VALIDATING = "validating"
    COMPLETED = "completed"


@dataclass
class IntentResult:
    """意图分类结果。

    字段说明：
      intent                        — 识别的意图类型（IntentType 枚举值）
      confidence                    — 分类置信度 [0, 1]
      stage                         — 当前任务阶段
      skills_to_load                — 需要加载的顶层 Skill 列表
      backend_skills_to_load_by_parent — 父 Skill → 后端子 Skill 列表映射
      tool_groups_to_enable         — 需要暴露的工具分组
      need_clarification            — 是否需要追问
      questions                     — 追问列表
      reason                        — 分类依据描述
    """

    intent: str
    confidence: float
    stage: str
    skills_to_load: list[str] = field(default_factory=list)
    backend_skills_to_load_by_parent: dict[str, list[str]] = field(default_factory=dict)
    tool_groups_to_enable: list[str] = field(default_factory=list)
    need_clarification: bool = False
    questions: list[str] = field(default_factory=list)
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        d: dict[str, Any] = {
            "intent": self.intent,
            "confidence": self.confidence,
            "stage": self.stage,
            "skills_to_load": self.skills_to_load,
            "backend_skills_to_load_by_parent": self.backend_skills_to_load_by_parent,
            "tool_groups_to_enable": self.tool_groups_to_enable,
            "need_clarification": self.need_clarification,
            "questions": self.questions,
            "reason": self.reason,
        }
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> IntentResult:
        return cls(
            intent=d["intent"],
            confidence=d["confidence"],
            stage=d.get("stage", "idle"),
            skills_to_load=d.get("skills_to_load", []),
            backend_skills_to_load_by_parent=d.get("backend_skills_to_load_by_parent", {}),
            tool_groups_to_enable=d.get("tool_groups_to_enable", []),
            need_clarification=d.get("need_clarification", False),
            questions=d.get("questions", []),
            reason=d.get("reason", ""),
        )


@dataclass
class RouterInput:
    """Router 输入。包含用户消息和当前上下文。"""

    user_message: str
    conversation_summary: str | None = None
    current_stage: str | None = None
    active_case: dict[str, Any] | None = None
    active_job: dict[str, Any] | None = None
    available_artifacts: list[dict[str, Any]] | None = None
    last_tool_result: str | None = None
