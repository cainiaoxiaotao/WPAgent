"""RuntimePreparation 集成测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.capabilities.task_routing import (
    RouterInput,
    RuntimePreparation,
    SimulationIntentRouter,
    ToolGroupRegistry,
)
from app.capabilities.task_routing.tool_group_registry import ToolGroupRegistryError
from app.skills import SkillLoader


_V4_ROOT = Path(__file__).resolve().parent.parent
_SKILLS_ROOT = _V4_ROOT / "docs" / "refactor" / "skills"
_TOOL_GROUPS_PATH = (
    _V4_ROOT
    / "app"
    / "capabilities"
    / "task_routing"
    / "config"
    / "tool_groups.yaml"
)


@pytest.fixture
def preparation() -> RuntimePreparation:
    return RuntimePreparation(
        router=SimulationIntentRouter(),
        skill_loader=SkillLoader(skills_root=_SKILLS_ROOT),
        tool_group_registry=ToolGroupRegistry(config_path=_TOOL_GROUPS_PATH),
    )


class TestRuntimePreparation:
    def test_general_chat_preparation_has_no_skills_or_tools(
        self,
        preparation: RuntimePreparation,
    ):
        result = preparation.prepare(RouterInput(user_message="你好"))

        assert result.intent == "general_chat"
        assert result.top_level_skill_names() == []
        assert result.backend_skill_names_by_parent() == {}
        assert result.tool_group_names() == []
        assert result.top_level_prompt_context == ""
        assert result.ready_for_runtime is True

    def test_wrf_to_palm_preparation_loads_top_level_and_backend_skills(
        self,
        preparation: RuntimePreparation,
    ):
        result = preparation.prepare(
            RouterInput(user_message="用WRF驱动PALM做嵌套模拟")
        )

        assert result.intent == "wrf_to_palm_simulation"
        assert "simulation-planning" in result.top_level_skill_names()
        assert "palm-driver-generation" in result.top_level_skill_names()
        assert "palmpy-workflow" not in result.top_level_skill_names()
        assert result.backend_skill_names_by_parent()["palm-driver-generation"] == [
            "palmpy-workflow",
            "wrf4palm-workflow",
        ]
        assert "wrf" in result.tool_group_names()
        assert "palm" in result.tool_group_names()
        assert "## Skill: simulation-planning" in result.top_level_prompt_context
        assert "## Skill: palmpy-workflow" not in result.top_level_prompt_context
        assert result.ready_for_runtime is True

    def test_backend_prompt_context_is_optional(self):
        prep = RuntimePreparation(
            router=SimulationIntentRouter(),
            skill_loader=SkillLoader(skills_root=_SKILLS_ROOT),
            tool_group_registry=ToolGroupRegistry(config_path=_TOOL_GROUPS_PATH),
            include_backend_prompt_context=True,
        )

        result = prep.prepare(RouterInput(user_message="用WRF驱动PALM做嵌套模拟"))

        assert "palm-driver-generation" in result.backend_prompt_context_by_parent
        backend_context = result.backend_prompt_context_by_parent["palm-driver-generation"]
        assert "## Skill: palmpy-workflow" in backend_context
        assert "## Skill: wrf4palm-workflow" in backend_context

    def test_visualization_preparation_validates_plot_group(
        self,
        preparation: RuntimePreparation,
    ):
        result = preparation.prepare(RouterInput(user_message="WRF运行完了，帮我画一下结果"))

        assert result.intent == "visualization"
        assert result.top_level_skill_names() == ["visualization-and-reporting"]
        assert "plot" in result.tool_group_names()
        assert result.ready_for_runtime is True

    def test_to_dict_contains_runtime_fields(self, preparation: RuntimePreparation):
        result = preparation.prepare(RouterInput(user_message="下载ERA5数据"))
        data = result.to_dict()

        assert data["intent_result"]["intent"] == "data_preparation"
        assert data["top_level_skill_names"] == ["data-preparation"]
        assert "data" in data["tool_group_names"]
        assert "ready_for_runtime" in data
        assert "warnings" in data

    def test_unknown_tool_group_is_rejected(self, tmp_path: Path):
        config_path = tmp_path / "tool_groups.yaml"
        config_path.write_text(
            "tool_groups:\n  case:\n    description: case only\n",
            encoding="utf-8",
        )
        prep = RuntimePreparation(
            router=SimulationIntentRouter(),
            skill_loader=SkillLoader(skills_root=_SKILLS_ROOT),
            tool_group_registry=ToolGroupRegistry(config_path=config_path),
        )

        with pytest.raises(ToolGroupRegistryError):
            prep.prepare(RouterInput(user_message="下载ERA5数据"))
