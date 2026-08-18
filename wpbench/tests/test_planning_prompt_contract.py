"""Prompt-contract tests for requirement clarification behavior."""

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def _read(relative_path: str) -> str:
    """Read one planning prompt file as UTF-8 text."""
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_planning_gate_separates_domain_extent_from_resolution() -> None:
    """Domain extent and input grids must not satisfy target resolution."""
    skill = _read("skills/simulation-planning/SKILL.md")
    requirement = _read(
        "skills/simulation-planning/references/requirement-analysis.md"
    )
    clarification = _read(
        "skills/simulation-planning/references/clarification-policy.md"
    )

    assert "模拟区域范围”和“目标水平分辨率" in skill
    assert "区域覆盖范围不是水平分辨率" in requirement
    assert "模拟区域边长或面积不是研究尺度" in clarification


def test_single_missing_item_contract_forbids_extra_questions() -> None:
    """One missing requirement should produce one focused question."""
    skill = _read("skills/simulation-planning/SKILL.md")
    clarification = _read(
        "skills/simulation-planning/references/clarification-policy.md"
    )

    assert "缺少一项时只问这一项" in skill
    assert "不要附带询问或建议嵌套层数" in skill
    assert "不要顺带要求或建议用户提供嵌套结构" in clarification


def test_complete_requirement_contract_requires_agent_technical_decisions() -> None:
    """Complete requests must not delegate technical configuration to users."""
    skill = _read("skills/simulation-planning/SKILL.md")
    clarification = _read(
        "skills/simulation-planning/references/clarification-policy.md"
    )
    plan = _read("skills/simulation-planning/references/plan-creation.md")

    assert "不得转交用户代替 Agent 做技术配置" in skill
    assert "不自动表示需要用户确认" in skill
    assert "只有这些情况需要确认" in clarification
    assert "不要在方案末尾机械增加“待确认项”" in clarification
    assert "不要把嵌套层数、物理方案、垂向网格" in plan


def test_user_facing_plan_hides_runtime_implementation_details() -> None:
    """User-facing plans should describe work, not runtime internals."""
    skill = _read("skills/simulation-planning/SKILL.md")
    handoff = _read("skills/simulation-planning/references/stage-handoff.md")

    assert "不要汇报 Skill 加载过程" in skill
    assert "面向用户应使用“数据准备”“配置生成”“运行监控”“结果验证”等业务名称" in handoff
    assert "不要展示 `load_skill`、tool group、工具数量" in handoff


def test_planning_only_response_does_not_request_blanket_approval() -> None:
    """A requested plan is a deliverable rather than another approval gate."""
    skill = _read("skills/simulation-planning/SKILL.md")
    handoff = _read("skills/simulation-planning/references/stage-handoff.md")

    assert "不要用“如果你认可”“请确认方案”结尾" in skill
    assert "不表示用户要求审批方案" in handoff


def test_plan_contract_preserves_numbers_and_artifact_provenance() -> None:
    """Plans must preserve user constraints and avoid guessed provenance."""
    requirement = _read(
        "skills/simulation-planning/references/requirement-analysis.md"
    )
    plan = _read("skills/simulation-planning/references/plan-creation.md")

    assert "不得根据文件用途猜测它由 PALMPY、WRF4PALM" in requirement
    assert "重复出现的数值必须完全一致" in requirement
    assert "不要把 smoke test 的运行时长写入正式模拟配置说明" in plan


def test_planning_only_reuse_uses_lightweight_path() -> None:
    """Planning-only reuse should start after accepted existing artifacts."""
    skill = _read("skills/simulation-planning/SKILL.md")
    plan = _read("skills/simulation-planning/references/plan-creation.md")

    assert "只规划任务的轻量路径" in skill
    assert "不读取 `user_config.yaml`，不检查远程环境" in skill
    assert "不继续读取环境、生命周期或执行细节文件" in skill
    assert "不要为了重新证明用户已给出的前提而增加独立的数据准备" in plan
    assert "不能再单独编号为一个业务阶段" in plan
    assert "不得出现“加载某 Skill”" in plan
    assert "本轮停在规划阶段；收到后续执行指令后" in plan
