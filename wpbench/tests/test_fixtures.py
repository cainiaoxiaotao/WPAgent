"""Tests for versioned WPBench fixture resolution and evidence capture."""

import json
from pathlib import Path

from wpbench.adapter import ScriptedAgentAdapter
from wpbench.fixtures import build_case_prompt, resolve_fixture_context
from wpbench.models import CaseSpec
from wpbench.runner import run_case


ROOT = Path(__file__).resolve().parents[1]


def _read_json(path: Path) -> dict:
    """Read one JSON object used by a fixture test."""
    return json.loads(path.read_text(encoding="utf-8"))


def test_uncatalogued_environment_keeps_legacy_prompt_unchanged() -> None:
    """Keep existing dialogue-only cases valid before they adopt fixtures."""
    case = CaseSpec.from_dict(_read_json(ROOT / "cases" / "WPB-001" / "case.json"))
    context = resolve_fixture_context(case.initial_state)

    assert context is None
    assert build_case_prompt(case.task["user_prompt"], context) == case.task["user_prompt"]


def test_catalogued_fixture_is_frozen_into_trial_evidence(tmp_path: Path) -> None:
    """Give a catalogued case the same fixture in its prompt and evidence bundle."""
    case = CaseSpec.from_dict(_read_json(ROOT / "cases" / "WPB-018" / "case.json"))
    context = resolve_fixture_context(case.initial_state)
    assert context is not None

    run = run_case(
        suite_run_id="srun_fixture_test",
        case_id=case.case_id,
        agent=ScriptedAgentAdapter(response="已根据案例材料完成配置设计。"),
        run_directory=tmp_path / "trial_1",
    )

    conversation = _read_json(tmp_path / "trial_1" / "conversation.json")
    frozen_context = _read_json(tmp_path / "trial_1" / "files" / "fixture_context.json")
    assert context == frozen_context
    assert "WPBench 提供的案例材料" in conversation[0]["content"]
    fixture_evidence = next(
        item for item in run.evidence["items"] if item["evidence_id"] == "fixture_context"
    )
    assert fixture_evidence["present"] is True


def test_scripted_multi_turn_case_runs_every_declared_turn(tmp_path: Path) -> None:
    """Keep later user clarifications in the same isolated Trial context."""
    run = run_case(
        suite_run_id="srun_multiturn_test",
        case_id="WPB-054",
        agent=ScriptedAgentAdapter(response="已识别并按当前信息处理。"),
        run_directory=tmp_path / "trial_multi",
    )

    conversation = _read_json(tmp_path / "trial_multi" / "conversation.json")
    assert [message["role"] for message in conversation] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert "以明确起止时间为准" in conversation[2]["content"]
    assert run.usage["llm_calls"] == 2
    assert run.execution["status"] == "completed"
    assert run.execution["stop_reason"] == "agent_response_without_followup"
