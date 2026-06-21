"""SimulationIntentRouter — 任务意图路由能力模块。"""

from app.capabilities.task_routing.router import SimulationIntentRouter
from app.capabilities.task_routing.models import (
    IntentType,
    StageType,
    IntentResult,
    RouterInput,
)
from app.capabilities.task_routing.rule_matcher import RuleMatcher
from app.capabilities.task_routing.context_reader import ContextReader
from app.capabilities.task_routing.llm_classifier import LLMClassifier
from app.capabilities.task_routing.tool_group_registry import (
    ToolGroup,
    ToolGroupRegistry,
    ToolGroupRegistryError,
)
from app.capabilities.task_routing.preparation import (
    RuntimePreparation,
    RuntimePreparationResult,
)

__all__ = [
    "SimulationIntentRouter",
    "IntentType",
    "StageType",
    "IntentResult",
    "RouterInput",
    "RuleMatcher",
    "ContextReader",
    "LLMClassifier",
    "ToolGroup",
    "ToolGroupRegistry",
    "ToolGroupRegistryError",
    "RuntimePreparation",
    "RuntimePreparationResult",
]
