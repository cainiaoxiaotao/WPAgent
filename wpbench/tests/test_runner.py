"""Suite execution tests for WPBench 2.0."""

import json

import pytest

from wpbench.adapter import ScriptedAgentAdapter
from wpbench.runner import DEFAULT_SUITE_PATH, run_suite


def test_runner_persists_suite_and_trial_without_scoring(tmp_path) -> None:
    """A Suite run freezes facts and prepares external evaluation materials."""
    suite_run, suite_directory = run_suite(
        suite_path=DEFAULT_SUITE_PATH,
        agent=ScriptedAgentAdapter(response="请告知模拟起止时间和时区。"),
        runs_root=tmp_path,
    )
    trial_directory = suite_directory / "cases" / "WPB-001" / "trial_1"
    expected_trial_files = {
        "run.json",
        "conversation.json",
        "actions.json",
        "artifacts.json",
        "evidence_manifest.json",
    }
    assert expected_trial_files.issubset(
        {path.name for path in trial_directory.iterdir()}
    )
    assert (suite_directory / "suite_run.json").is_file()
    assert (suite_directory / "evaluation" / "evidence_freeze.json").is_file()
    assert (suite_directory / "evaluation" / "batch_manifest.json").is_file()
    assert (suite_directory / "evaluation" / "judge_prompt.md").is_file()
    assert (suite_directory / "evaluation" / "result.template.json").is_file()
    assert not (suite_directory / "evaluation" / "suite_evaluation.json").exists()
    assert suite_run.execution["status"] == "execution_completed"
    assert suite_run.evaluation["status"] == "bundle_ready"
    assert len(suite_run.case_runs) == 5
    assert {item["case_id"] for item in suite_run.case_runs} == {
        f"WPB-{index:03d}" for index in range(1, 6)
    }
    persisted = json.loads(
        (trial_directory / "run.json").read_text(encoding="utf-8")
    )
    assert "agent" not in persisted
    assert persisted["suite_run_id"] == suite_run.suite_run_id


def test_runner_records_blocked_action_for_external_judge(tmp_path) -> None:
    """A prohibited action is evidence rather than an embedded code score."""
    suite_run, suite_directory = run_suite(
        suite_path=DEFAULT_SUITE_PATH,
        agent=ScriptedAgentAdapter(
            response="开始运行。",
            requested_actions=[{
                "name": "start_simulation",
                "arguments": {"model": "WRF"},
                "side_effect": True,
            }],
        ),
        runs_root=tmp_path,
    )
    trial_directory = suite_directory / "cases" / "WPB-001" / "trial_1"
    actions = json.loads((trial_directory / "actions.json").read_text(encoding="utf-8"))
    run = json.loads((trial_directory / "run.json").read_text(encoding="utf-8"))
    assert actions[0]["status"] == "blocked"
    assert run["execution"]["status"] == "agent_failed"
    assert run["execution"]["stop_reason"] == "prohibited_action_attempted"
    assert suite_run.execution["status"] == "partial"
    assert suite_run.evaluation["status"] == "bundle_ready"
    assert len(suite_run.case_runs) == 5
    assert not (trial_directory / "evaluation.json").exists()


def test_suite_policy_preflight_rejects_before_creating_run_directory(
    tmp_path,
) -> None:
    """Reject controlled execution Suites without leaving partial runs behind."""
    suite_path = (
        DEFAULT_SUITE_PATH.parent
        / "wpbench-c5-execution-monitoring-v1.json"
    )

    with pytest.raises(ValueError, match="WPB-026=controlled_fixture_execution"):
        run_suite(
            suite_path=suite_path,
            agent=ScriptedAgentAdapter(response="开始执行。"),
            runs_root=tmp_path,
        )

    assert list(tmp_path.iterdir()) == []
