"""Runtime lifecycle scope protection tests."""

from agent.runtime_core.lifecycle_context import (
    RuntimeLifecycleState,
    remember_lifecycle_ids,
)
from app.core.result import ServiceResult


def test_dependency_payload_does_not_switch_active_simulation_case():
    """Reading an upstream case must not replace the current PALM case."""
    state = RuntimeLifecycleState(
        project_id="proj_test",
        conversation_id="conv_test",
        simulation_case_id="sim_palm",
        workflow_step_id="step_palm",
    )

    remember_lifecycle_ids(
        state,
        {
            "simulation_case_id": "sim_wrf",
            "workflow_step_id": "step_wrf",
            "software_run_id": "swrun_wrf",
        },
    )

    assert state.simulation_case_id == "sim_palm"
    assert state.workflow_step_id == "step_palm"


def test_created_case_explicitly_switches_scope_and_clears_old_step():
    """Creating a new case is an intentional scope switch."""
    state = RuntimeLifecycleState(
        project_id="proj_test",
        conversation_id="conv_test",
        simulation_case_id="sim_old",
        workflow_step_id="step_old",
    )

    remember_lifecycle_ids(
        state,
        {
            "action": "created",
            "simulation_case_id": "sim_new",
        },
    )

    assert state.simulation_case_id == "sim_new"
    assert state.workflow_step_id is None


def test_template_placeholders_do_not_update_runtime_scope():
    """JSON templates contain placeholder fields, not real lifecycle IDs."""
    state = RuntimeLifecycleState(
        project_id="proj_test",
        conversation_id="conv_test",
        simulation_case_id="sim_real",
        workflow_step_id="step_real",
    )

    remember_lifecycle_ids(
        state,
        {
            "simulation_case_id": "__simulation_case_id__",
            "workflow_step_id": "__workflow_step_id__",
            "nested": {
                "simulation_case_id": "__SIMULATION_CASE_ID__",
                "workflow_step_id": "__WORKFLOW_STEP_ID__",
            },
        },
    )

    assert state.simulation_case_id == "sim_real"
    assert state.workflow_step_id == "step_real"


def test_service_result_failed_accepts_message_only():
    """Provider validation failures must remain structured results."""
    result = ServiceResult.failed(message="input validation failed")

    assert result.status == "failed"
    assert result.message == "input validation failed"
    assert result.error is not None
