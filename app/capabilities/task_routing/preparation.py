"""RuntimePreparation — runtime 接入前的只读预处理层。

本模块把 SimulationIntentRouter、SkillLoader 和 ToolGroupRegistry 串起来：
  user message/context → intent result → loaded skills → validated tool groups。

它不调用 LLM，不执行 tool，也不修改 agent/runtime.py。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.capabilities.task_routing.models import IntentResult, RouterInput
from app.capabilities.task_routing.router import SimulationIntentRouter
from app.capabilities.task_routing.tool_group_registry import ToolGroup, ToolGroupRegistry
from app.skills import SkillDocument, SkillLoadBundle, SkillLoader


@dataclass
class RuntimePreparationResult:
    """一次 runtime 预处理结果。"""

    intent_result: IntentResult
    skill_bundle: SkillLoadBundle
    tool_groups: list[ToolGroup]
    top_level_prompt_context: str = ""
    backend_prompt_context_by_parent: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)

    @property
    def intent(self) -> str:
        return self.intent_result.intent

    @property
    def ready_for_runtime(self) -> bool:
        """预处理是否可交给 runtime 使用。"""
        return not self.warnings

    def top_level_skill_names(self) -> list[str]:
        return [doc.name for doc in self.skill_bundle.top_level_skills]

    def backend_skill_names_by_parent(self) -> dict[str, list[str]]:
        return {
            parent: [doc.name for doc in docs]
            for parent, docs in self.skill_bundle.backend_skills_by_parent.items()
        }

    def tool_group_names(self) -> list[str]:
        return [group.name for group in self.tool_groups]

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent_result": self.intent_result.to_dict(),
            "top_level_skill_names": self.top_level_skill_names(),
            "backend_skill_names_by_parent": self.backend_skill_names_by_parent(),
            "tool_group_names": self.tool_group_names(),
            "top_level_prompt_context": self.top_level_prompt_context,
            "backend_prompt_context_by_parent": self.backend_prompt_context_by_parent,
            "warnings": self.warnings,
            "ready_for_runtime": self.ready_for_runtime,
        }


class RuntimePreparation:
    """runtime 接入前的预处理编排器。"""

    def __init__(
        self,
        router: SimulationIntentRouter | None = None,
        skill_loader: SkillLoader | None = None,
        tool_group_registry: ToolGroupRegistry | None = None,
        include_backend_prompt_context: bool = False,
    ) -> None:
        self.router = router or SimulationIntentRouter()
        self.skill_loader = skill_loader or SkillLoader()
        self.tool_group_registry = tool_group_registry or ToolGroupRegistry()
        self.include_backend_prompt_context = include_backend_prompt_context

    def prepare(self, router_input: RouterInput) -> RuntimePreparationResult:
        """生成 runtime 预处理结果。"""
        intent_result = self.router.classify(router_input)
        skill_bundle = self.skill_loader.load_for_intent_result(intent_result)
        tool_groups = self.tool_group_registry.select_groups(
            intent_result.tool_groups_to_enable
        )

        top_level_prompt_context = self._build_top_level_context(skill_bundle)
        backend_prompt_context_by_parent = self._build_backend_contexts(skill_bundle)

        warnings = self._collect_warnings(intent_result, skill_bundle)

        return RuntimePreparationResult(
            intent_result=intent_result,
            skill_bundle=skill_bundle,
            tool_groups=tool_groups,
            top_level_prompt_context=top_level_prompt_context,
            backend_prompt_context_by_parent=backend_prompt_context_by_parent,
            warnings=warnings,
        )

    def _build_top_level_context(self, skill_bundle: SkillLoadBundle) -> str:
        if not skill_bundle.top_level_skills:
            return ""
        return self.skill_loader.build_prompt_context(
            skill_bundle.top_level_skills,
            title="Loaded Top-Level Skills",
        )

    def _build_backend_contexts(
        self,
        skill_bundle: SkillLoadBundle,
    ) -> dict[str, str]:
        if not self.include_backend_prompt_context:
            return {}
        contexts: dict[str, str] = {}
        for parent, docs in skill_bundle.backend_skills_by_parent.items():
            contexts[parent] = self.skill_loader.build_prompt_context(
                docs,
                title=f"Loaded Backend Skills For {parent}",
            )
        return contexts

    @staticmethod
    def _collect_warnings(
        intent_result: IntentResult,
        skill_bundle: SkillLoadBundle,
    ) -> list[str]:
        warnings: list[str] = []

        loaded_top_level = {doc.name for doc in skill_bundle.top_level_skills}
        requested_top_level = set(intent_result.skills_to_load)
        if loaded_top_level != requested_top_level:
            warnings.append("loaded_top_level_skills_do_not_match_intent_result")

        for parent in intent_result.backend_skills_to_load_by_parent:
            if parent not in requested_top_level:
                warnings.append(f"backend_parent_not_loaded:{parent}")

        return warnings
