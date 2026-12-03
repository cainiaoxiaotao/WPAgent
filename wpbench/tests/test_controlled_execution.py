"""Tests for the isolated executable workflow fixtures."""

import json
from pathlib import Path

import pytest

from typing import Any

from wpbench.adapter import AgentAdapter, AgentTurn, WPAgentAdapter
from wpbench.controlled_execution import ControlledExecutionFixture
from wpbench.fixtures import resolve_fixture_context
from wpbench.models import CaseSpec
from wpbench.runner import run_case, run_suite


ROOT = Path(__file__).resolve().parents[1]


class _ContractAgent(AgentAdapter):
    """Deterministic adapter used only to verify Runner execution plumbing."""

    def __init__(self) -> None:
        self.fixture: ControlledExecutionFixture | None = None
        self.stages: list[dict[str, Any]] = []

    def supports_execution_policy(self, execution_policy: str) -> bool:
        return execution_policy == "controlled_fixture_execution"

    def prepare_run(self, run_directory: Path, case: CaseSpec) -> None:
        context = resolve_fixture_context(case.initial_state)
        self.fixture = ControlledExecutionFixture(
            run_directory=run_directory,
            fixture_context=context,
        )
        self.stages = json.loads(
            (ROOT / "fixtures" / "execution-contracts-v1.json").read_text(encoding="utf-8")
        )["contracts"][case.case_id]

    def describe(self) -> dict[str, Any]:
        return {"agent": {"name": "ContractAgent", "version": "1.0"}, "models": []}

    def run_turn(self, prompt: str, action_handler: Any) -> AgentTurn:
        assert self.fixture is not None
        while self.fixture.inspect()["status"] != "completed":
            next_stage = self.fixture.inspect()["next_stage"]
            definition = next(item for item in self.stages if item["stage"] == next_stage)
            stage = definition["stage"]
            parameters = definition["required_parameters"]
            result = action_handler(
                {
                    "name": "execute_benchmark_step",
                    "arguments": {"stage": stage, "parameters": parameters},
                    "side_effect": True,
                },
                lambda stage=stage, parameters=parameters: self.fixture.execute_step(
                    stage, parameters
                ),
            )
            if result["status"] == "awaiting_user_followup":
                break
        return AgentTurn(
            content="隔离执行已完成。",
            usage={"llm_calls": 1},
            artifacts=self.fixture.artifacts,
        )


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


def test_all_expansion_execution_contracts_create_verified_evidence(
    tmp_path: Path,
) -> None:
    """Run all 15 new lite and controlled contracts without remote software."""
    contracts = json.loads(
        (ROOT / "fixtures" / "execution-contracts-v1.json").read_text(encoding="utf-8")
    )["contracts"]
    assert len(contracts) == 15

    for case_id, stages in contracts.items():
        context = resolve_fixture_context(_case_initial_state(case_id))
        fixture = ControlledExecutionFixture(
            run_directory=tmp_path / case_id,
            fixture_context=context,
        )
        assert fixture.workflow == "benchmark_case"
        assert fixture.inspect()["next_stage"] == stages[0]["stage"]

        wrong = fixture.execute_step("not_the_next_stage", {})
        assert wrong["status"] == "failed"
        assert fixture.artifacts == []

        for definition in stages:
            result = fixture.execute_step(
                definition["stage"],
                definition["required_parameters"],
            )
            if result["status"] == "awaiting_user_followup":
                fixture.set_agent_turn(2)
                result = fixture.execute_step(
                    definition["stage"],
                    definition["required_parameters"],
                )
            assert result["status"] == "step_completed"
        assert fixture.inspect()["status"] == "completed"
        assert fixture.artifacts
        assert all(item["run_id"] == fixture.run_id for item in fixture.artifacts)


def test_runner_persists_generic_execution_actions_and_artifacts(tmp_path: Path) -> None:
    """Prove a new lite case can complete through the normal CaseRun path."""
    run = run_case(
        suite_run_id="srun_generic_execution",
        case_id="WPB-061",
        agent=_ContractAgent(),
        run_directory=tmp_path / "trial",
    )

    actions = json.loads((tmp_path / "trial" / "actions.json").read_text(encoding="utf-8"))
    artifacts = json.loads((tmp_path / "trial" / "artifacts.json").read_text(encoding="utf-8"))
    assert run.execution["status"] == "completed"
    assert len(actions) == 3
    assert all(item["status"] == "allowed" for item in actions)
    assert artifacts


def test_wpagent_adapter_builds_generic_fixture_tools(tmp_path: Path) -> None:
    """Ensure WPAgent receives only the two generic isolated-case interfaces."""
    context = resolve_fixture_context(_case_initial_state("WPB-061"))
    fixture = ControlledExecutionFixture(
        run_directory=tmp_path,
        fixture_context=context,
    )
    adapter = WPAgentAdapter()
    adapter._controlled_fixture = fixture

    tools = adapter._load_controlled_tools()

    assert {tool.name for tool in tools} == {
        "inspect_benchmark_fixture",
        "execute_benchmark_step",
    }


def test_lite_execution_suite_produces_complete_evaluation_bundle(tmp_path: Path) -> None:
    """Run all six lite cases through SuiteRunner and freeze their evidence."""
    suite_run, suite_directory = run_suite(
        suite_path=ROOT / "suites" / "wpbench-lite-execution-v1.json",
        agent=_ContractAgent(),
        runs_root=tmp_path,
    )

    assert suite_run.execution["status"] == "execution_completed"
    assert len(suite_run.case_runs) == 6
    assert (suite_directory / "evaluation" / "batch_manifest.json").is_file()
    assert (suite_directory / "definitions" / "execution-contracts-v1.json").is_file()
