"""SkillLoader 和 ToolGroupRegistry 测试。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.capabilities.task_routing import (
    RouterInput,
    SimulationIntentRouter,
    ToolGroupRegistry,
    ToolGroupRegistryError,
)
from app.skills import (
    InvalidSkillNameError,
    SkillLoader,
    SkillNotFoundError,
)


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
def skill_loader() -> SkillLoader:
    return SkillLoader(skills_root=_SKILLS_ROOT)


@pytest.fixture
def tool_group_registry() -> ToolGroupRegistry:
    return ToolGroupRegistry(config_path=_TOOL_GROUPS_PATH)


class TestSkillLoader:
    def test_load_top_level_skill(self, skill_loader: SkillLoader):
        doc = skill_loader.load_skill("simulation-planning")
        assert doc.name == "simulation-planning"
        assert doc.kind == "top_level"
        assert "simulation-planning" in doc.content

    def test_backend_skills_are_not_top_level(self, skill_loader: SkillLoader):
        top_level = skill_loader.list_top_level_skill_names()
        assert "palm-driver-generation" in top_level
        assert "palmpy-workflow" not in top_level
        assert "wrf4palm-workflow" not in top_level

    def test_list_all_skills_includes_backend(self, skill_loader: SkillLoader):
        all_skills = skill_loader.list_skill_names(include_backend=True)
        assert "palmpy-workflow" in all_skills
        assert "wrf4palm-workflow" in all_skills

    def test_invalid_skill_name_rejected(self, skill_loader: SkillLoader):
        with pytest.raises(InvalidSkillNameError):
            skill_loader.load_skill("../simulation-planning")

    def test_missing_skill_rejected(self, skill_loader: SkillLoader):
        with pytest.raises(SkillNotFoundError):
            skill_loader.load_skill("missing-skill")

    def test_load_backend_skills_by_parent(self, skill_loader: SkillLoader):
        loaded = skill_loader.load_backend_skills_by_parent({
            "palm-driver-generation": ["palmpy-workflow", "wrf4palm-workflow"]
        })
        assert "palm-driver-generation" in loaded
        assert [doc.kind for doc in loaded["palm-driver-generation"]] == [
            "backend",
            "backend",
        ]

    def test_build_prompt_context(self, skill_loader: SkillLoader):
        docs = skill_loader.load_many(["simulation-planning", "data-preparation"])
        context = skill_loader.build_prompt_context(docs)
        assert "# Loaded Skills" in context
        assert "## Skill: simulation-planning" in context
        assert "## Skill: data-preparation" in context


class TestToolGroupRegistry:
    def test_list_groups(self, tool_group_registry: ToolGroupRegistry):
        groups = tool_group_registry.list_group_names()
        assert "case" in groups
        assert "wrf" in groups
        assert "palm" in groups
        assert "simulation_status" in groups

    def test_get_group(self, tool_group_registry: ToolGroupRegistry):
        group = tool_group_registry.get_group("knowledge")
        assert group is not None
        assert group.name == "knowledge"
        assert group.description

    def test_validate_groups_success(self, tool_group_registry: ToolGroupRegistry):
        result = tool_group_registry.validate_groups(["case", "plan", "artifact"])
        assert result["valid"] is True
        assert result["unknown_groups"] == []

    def test_validate_groups_failure(self, tool_group_registry: ToolGroupRegistry):
        result = tool_group_registry.validate_groups(["case", "unknown"])
        assert result["valid"] is False
        assert result["unknown_groups"] == ["unknown"]

    def test_select_groups_rejects_unknown(self, tool_group_registry: ToolGroupRegistry):
        with pytest.raises(ToolGroupRegistryError):
            tool_group_registry.select_groups(["case", "unknown"])


class TestRouterLoaderIntegration:
    def test_wrf_to_palm_router_output_loads_expected_skills(
        self,
        skill_loader: SkillLoader,
        tool_group_registry: ToolGroupRegistry,
    ):
        router = SimulationIntentRouter()
        result = router.classify(RouterInput(user_message="用WRF驱动PALM做嵌套模拟"))

        bundle = skill_loader.load_for_intent_result(result)
        top_level_names = [doc.name for doc in bundle.top_level_skills]

        assert "palm-driver-generation" in top_level_names
        assert "palmpy-workflow" not in top_level_names
        assert "wrf4palm-workflow" not in top_level_names
        assert "palm-driver-generation" in bundle.backend_skills_by_parent
        assert [
            doc.name for doc in bundle.backend_skills_by_parent["palm-driver-generation"]
        ] == ["palmpy-workflow", "wrf4palm-workflow"]

        group_validation = tool_group_registry.validate_groups(result.tool_groups_to_enable)
        assert group_validation["valid"] is True
