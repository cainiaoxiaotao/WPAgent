from pathlib import Path

from agent.tools import collect_all_grouped_tools
from agent.tools.wrf.tools import _wrf_next_step_guidance
from app.skills.loader import SkillLoader


def test_wrf_namelist_generation_exposes_only_the_save_tool():
    """旧硬编码生成工具必须保持不可见，LLM 只能调用保存工具。"""
    tool_names = {tool.name for tool in collect_all_grouped_tools()}

    assert "save_namelist_config" in tool_names
    assert "generate_namelist" not in tool_names


def test_wrf_namelist_generation_loads_official_templates_and_web_tools():
    """Namelist Skill 必须能读取资料并调用 Python 计算 domain。"""
    document = SkillLoader().load_skill("wrf-namelist-generation")
    skill_dir = Path(document.path).parent

    assert "web" in document.metadata["tool_groups"]
    assert "execution" in document.metadata["tool_groups"]
    assert "web_search" in document.content
    assert "execute_python" in document.content
    assert (skill_dir / "templates/wps/namelist.wps.wps-4.6.0-default").is_file()
    assert (skill_dir / "templates/wrf/namelist.input.wrf-4.7.1-em-real-default").is_file()


def test_met_em_gate_failure_routes_back_to_namelist_generation():
    """met_em 与 namelist 不兼容时，必须回到配置生成而不是继续执行 real.exe。"""
    guidance = _wrf_next_step_guidance("met_em_gate", status="failed")

    assert guidance["completion_level"] == "blocked"
    assert guidance["recommended_next_skill"] == "wrf-namelist-generation"
    assert "met_em_namelist_compatibility" in guidance["unmet_requirements"]
