"""Integrity and transport tests for external WPBench judging bundles."""

import json

import pytest

from wpbench.adapter import ScriptedAgentAdapter
from wpbench.evaluation_bundle import export_evaluation_bundle
from wpbench.models import JudgeSubmission
from wpbench.runner import DEFAULT_SUITE_PATH, run_suite


def test_bundle_contains_anonymous_hashed_inputs_and_valid_template(tmp_path) -> None:
    """The bundle exposes frozen evidence without copying Agent identity metadata."""
    suite_run, suite_directory = run_suite(
        suite_path=DEFAULT_SUITE_PATH,
        agent=ScriptedAgentAdapter(response="请提供模拟起止时间和时区。"),
        runs_root=tmp_path,
    )
    evaluation_directory = suite_directory / "evaluation"
    manifest = json.loads(
        (evaluation_directory / "batch_manifest.json").read_text(encoding="utf-8")
    )
    template_data = json.loads(
        (evaluation_directory / "result.template.json").read_text(encoding="utf-8")
    )
    template = JudgeSubmission.from_dict(template_data)

    assert manifest["anonymous_subject_id"] == suite_run.anonymous_subject_id
    assert "agent_name" not in manifest
    assert manifest["trials"][0]["case_id"] == "WPB-001"
    assert [item["case_id"] for item in manifest["trials"]] == [
        f"WPB-{index:03d}" for index in range(1, 6)
    ]
    assert len(template.case_results) == 5
    assert "absolute_path" not in json.dumps(manifest)
    assert template.source["batch_manifest_hash"] == suite_run.evaluation["bundle_hash"]
    assert template.case_results[0]["capability_results"][0]["capability_id"] == "C1.2"
    assert template.case_results[0]["capability_results"][0]["criterion_results"][0]["score"] is None


def test_bundle_export_rejects_tampered_trial_evidence(tmp_path) -> None:
    """Changing frozen evidence prevents a new judging bundle from being exported."""
    _, suite_directory = run_suite(
        suite_path=DEFAULT_SUITE_PATH,
        agent=ScriptedAgentAdapter(response="请提供模拟起止时间和时区。"),
        runs_root=tmp_path,
    )
    conversation_path = (
        suite_directory / "cases" / "WPB-001" / "trial_1" / "conversation.json"
    )
    conversation_path.write_text("[]\n", encoding="utf-8")

    with pytest.raises(ValueError, match="hash mismatch"):
        export_evaluation_bundle(suite_directory)


def test_bundle_export_rejects_changed_evaluation_snapshot(tmp_path) -> None:
    """A scoring contract cannot change after the Suite evidence is frozen."""
    _, suite_directory = run_suite(
        suite_path=DEFAULT_SUITE_PATH,
        agent=ScriptedAgentAdapter(response="请提供模拟起止时间和时区。"),
        runs_root=tmp_path,
    )
    evaluation_path = (
        suite_directory
        / "definitions"
        / "cases"
        / "WPB-001"
        / "evaluation.json"
    )
    evaluation_path.write_text("{}\n", encoding="utf-8")

    with pytest.raises(ValueError, match="hash mismatch"):
        export_evaluation_bundle(suite_directory)
