"""Atomic Skill and tool-set transitions for the runtime loop."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from agno.tools.function import Function

from agent.runtime_core.preparation import build_active_tools, build_tool_schemas
from agent.tools.group_registry import collect_tools_for_groups
from app.skills.loader import SkillLoader
from app.skills.models import SkillDocument


@dataclass
class ActiveCapabilityState:
    """Skills currently active in one AgentRun."""

    stage_skill_names: list[str] = field(default_factory=list)
    appended_skill_names: list[str] = field(default_factory=list)

    def all_skill_names(self) -> list[str]:
        """Return active Skill names in stable, duplicate-free order."""
        return _dedupe(self.stage_skill_names + self.appended_skill_names)


@dataclass
class CapabilityTransition:
    """A fully validated capability change that is safe to apply atomically."""

    mode: str
    reason: str
    requested_documents: list[SkillDocument]
    active_documents: list[SkillDocument]
    state: ActiveCapabilityState
    tool_group_names: list[str]
    active_tools: dict[str, Function]
    tool_schemas: list[dict[str, Any]]
    added_tool_names: list[str]
    removed_tool_names: list[str]

    def result_payload(
        self,
        already_delivered_skill_names: set[str] | None = None,
    ) -> dict[str, Any]:
        """Build the complete tool result shown to the next LLM round."""
        already_delivered = already_delivered_skill_names or set()
        return {
            "status": "ok",
            "mode": self.mode,
            "reason": self.reason,
            "loaded_skills": [
                {
                    "name": doc.name,
                    "kind": doc.kind,
                    "path": doc.path,
                    "metadata": doc.metadata,
                    "content": (
                        "" if doc.name in already_delivered else doc.content
                    ),
                    "delivery_status": (
                        "already_available"
                        if doc.name in already_delivered
                        else "loaded"
                    ),
                }
                for doc in self.requested_documents
            ],
            "active_skill_names": self.state.all_skill_names(),
            "active_tool_groups": self.tool_group_names,
            "added_tool_names": self.added_tool_names,
            "removed_tool_names": self.removed_tool_names,
            "tool_count": len(self.active_tools),
        }

    def result_json(
        self,
        already_delivered_skill_names: set[str] | None = None,
    ) -> str:
        """Serialize the complete transition result for a tool Message."""
        return json.dumps(
            self.result_payload(already_delivered_skill_names),
            ensure_ascii=False,
        )


def _dedupe(values: list[str]) -> list[str]:
    """Return strings in first-seen order without duplicates."""
    return list(dict.fromkeys(values))


def parse_skill_names_json(raw: str) -> list[str]:
    """Parse the load_skill JSON string or array argument."""
    if not raw:
        raise ValueError("skill_names_json 不能为空")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ValueError(f"skill_names_json 不是合法 JSON: {exc}") from exc
    if isinstance(parsed, str):
        names = [parsed]
    elif isinstance(parsed, list):
        names = parsed
    else:
        raise ValueError("skill_names_json 必须是 JSON string 或 JSON array")
    if not names or not all(isinstance(name, str) and name for name in names):
        raise ValueError("skill_names_json 必须包含至少一个非空 Skill 名称")
    return _dedupe(names)


def _validate_document_tool_groups(document: SkillDocument) -> list[str]:
    """Read and validate one Skill's tool_groups frontmatter field."""
    group_names = document.metadata.get("tool_groups", [])
    if not isinstance(group_names, list) or not all(
        isinstance(name, str) and name for name in group_names
    ):
        raise ValueError(f"Skill {document.name} 的 tool_groups 必须是字符串列表")
    return group_names


def build_capability_transition(
    *,
    skill_names_json: str,
    mode: str,
    reason: str,
    current_state: ActiveCapabilityState,
    current_tools: dict[str, Function],
    all_tools: dict[str, Function],
    skill_loader: SkillLoader | None = None,
) -> CapabilityTransition:
    """Validate and build a Skill transition without mutating Runtime state."""
    if mode not in {"stage", "append"}:
        raise ValueError("mode 只能是 stage 或 append")

    loader = skill_loader or SkillLoader()
    requested_names = loader.resolve_required_skill_names(
        parse_skill_names_json(skill_names_json)
    )
    requested_documents = loader.load_many(requested_names)

    if mode == "stage":
        next_state = ActiveCapabilityState(
            stage_skill_names=requested_names,
            appended_skill_names=[
                name
                for name in current_state.appended_skill_names
                if name not in requested_names
            ],
        )
    else:
        appended_requests = [
            name
            for name in requested_names
            if name not in current_state.stage_skill_names
        ]
        next_state = ActiveCapabilityState(
            stage_skill_names=list(current_state.stage_skill_names),
            appended_skill_names=_dedupe(
                current_state.appended_skill_names + appended_requests
            ),
        )

    active_documents = loader.load_many_with_dependencies(next_state.all_skill_names())
    tool_group_names: list[str] = []
    for document in active_documents:
        tool_group_names.extend(_validate_document_tool_groups(document))
    tool_group_names = _dedupe(tool_group_names)

    selected_tools = collect_tools_for_groups(tool_group_names)
    active_tools = build_active_tools(all_tools, selected_tools)
    tool_schemas = build_tool_schemas(active_tools)
    previous_names = set(current_tools)
    next_names = set(active_tools)

    return CapabilityTransition(
        mode=mode,
        reason=reason,
        requested_documents=requested_documents,
        active_documents=active_documents,
        state=next_state,
        tool_group_names=tool_group_names,
        active_tools=active_tools,
        tool_schemas=tool_schemas,
        added_tool_names=sorted(next_names - previous_names),
        removed_tool_names=sorted(previous_names - next_names),
    )
