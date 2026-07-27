"""Runtime 动态 Skill 与 WorkflowStep 对齐规则测试。"""

from types import SimpleNamespace

from agent.runtime import _unsatisfied_workflow_step_dependencies


def _step(step_id: str, status: str, dependencies: list[str] | None = None):
    """创建只包含对齐判断所需字段的轻量步骤。"""
    return SimpleNamespace(
        workflow_step_id=step_id,
        lifecycle_status=status,
        depends_on_step_ids=dependencies or [],
    )


def test_pending_dependency_prevents_stage_alignment():
    """前置步骤未完成时，后续 Skill 不得提前接管 Runtime 指针。"""
    generation = _step("step_generation", "running")
    validation = _step(
        "step_validation",
        "pending",
        ["step_generation"],
    )

    assert _unsatisfied_workflow_step_dependencies(
        validation,
        [generation, validation],
    ) == ["step_generation"]


def test_completed_dependency_allows_stage_alignment():
    """前置步骤完成后，后续步骤才具备对齐条件。"""
    generation = _step("step_generation", "completed")
    validation = _step(
        "step_validation",
        "pending",
        ["step_generation"],
    )

    assert _unsatisfied_workflow_step_dependencies(
        validation,
        [generation, validation],
    ) == []
