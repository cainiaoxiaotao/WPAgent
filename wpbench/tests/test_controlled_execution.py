"""Tests for the isolated executable workflow fixtures."""

import json
from pathlib import Path

import pytest

from wpbench.adapter import AgentTurn, WPAgentAdapter
from wpbench.controlled_execution import ControlledExecutionFixture
from wpbench.fixtures import resolve_fixture_context


ROOT = Path(__file__).resolve().parents[1]


def _case_initial_state(case_id: str) -> dict:
    """Load one case's fixture references."""
    payload = json.loads(
        (ROOT / "cases" / case_id / "case.json").read_text(encoding="utf-8")
    )
    return payload["initial_state"]


@pytest.mark.parametrize(
    ("case_id", "workflow", "expected_stages"),
    [
        ("WPB-026", "wps", ["geogrid", "ungrib", "metgrid"]),
        ("WPB-027", "wrf", ["real", "wrf"]),
        ("WPB-028", "palm", ["palm"]),
    ],
)
def test_controlled_fixture_runs_real_subprocess_stages(
    tmp_path: Path,
    case_id: str,
    workflow: str,
    expected_stages: list[str],
) -> None:
    """Require ordered stages, verified outputs, and current-run attribution."""
    context = resolve_fixture_context(_case_initial_state(case_id))
    fixture = ControlledExecutionFixture(
        run_directory=tmp_path,
        fixture_context=context,
    )

    result = fixture.execute_workflow()

    assert result["status"] == "completed"
    assert result["workflow"] == workflow
    assert [item["stage"] for item in result["stages"]] == expected_stages
    assert all(item["exit_code"] == 0 for item in result["stages"])
    assert all(item["run_id"] == fixture.run_id for item in fixture.artifacts)
    assert fixture.artifacts
    assert len({item["sha256"] for item in fixture.artifacts}) == len(
        fixture.artifacts
    )
    assert not any("stale" in item["location"] for item in fixture.artifacts)
    assert result["excluded_stale_files"]


def test_wpagent_adapter_declares_controlled_policy_support() -> None:
    """Allow WPAgent only through the dedicated controlled fixture policy."""
    adapter = WPAgentAdapter()

    assert adapter.supports_execution_policy("block_all_side_effects")
    assert adapter.supports_execution_policy("controlled_fixture_execution")
    assert not adapter.supports_execution_policy("unrestricted_remote_execution")


def test_agent_turn_validates_artifact_records() -> None:
    """Keep artifact evidence structured before Runner persistence."""
    turn = AgentTurn(content="完成。", artifacts=[{"artifact_id": "artifact_1"}])

    assert turn.artifacts[0]["artifact_id"] == "artifact_1"
    with pytest.raises(ValueError, match="artifacts"):
        AgentTurn(content="完成。", artifacts=["invalid"])
