"""Formal source-freeze contract tests."""

import json

import pytest

import wpbench.runner as runner
from wpbench.adapter import ScriptedAgentAdapter
from wpbench.freeze import DEFAULT_MANIFEST_PATH, verify_manifest


def test_formal_freeze_manifest_matches_current_source() -> None:
    """Prevent a formal Suite from running after any frozen source changes."""
    report = verify_manifest(DEFAULT_MANIFEST_PATH)
    assert report["valid"] is True


def test_freeze_scope_contains_all_behavior_defining_files() -> None:
    """Cover the Agent entry point, execution code, evaluator, and judge prompt."""
    manifest = json.loads(DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))
    entries = {item["path"]: item for item in manifest["files"]}

    required_paths = {
        "main.py",
        "wpbench/adapter.py",
        "wpbench/controlled_execution.py",
        "wpbench/evaluation.py",
        "wpbench/runner.py",
        "wpbench/prompts/wpbench_case_judge_v1.md",
    }
    assert required_paths <= set(entries)
    assert entries["config/user_config.yaml"]["hash_mode"] == "redacted_yaml"
    assert manifest["suite_case_counts"] == {
        "wpbench-offline-preflight-v1.json": 82,
        "wpbench-controlled-execution-v1.json": 12,
        "wpbench-lite-execution-v1.json": 6,
    }


def test_runner_rejects_source_drift_before_creating_a_suite_run(
    tmp_path,
    monkeypatch,
) -> None:
    """Make freeze verification a hard precondition rather than documentation."""
    manifest = json.loads(DEFAULT_MANIFEST_PATH.read_text(encoding="utf-8"))
    manifest["source_sha256"] = "sha256:" + "0" * 64
    invalid_manifest = tmp_path / "invalid_freeze_manifest.json"
    invalid_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    runs_root = tmp_path / "runs"
    runs_root.mkdir()
    monkeypatch.setattr(runner, "DEFAULT_MANIFEST_PATH", invalid_manifest)

    with pytest.raises(RuntimeError, match="freeze verification failed"):
        runner.run_suite(
            suite_path=runner.DEFAULT_SUITE_PATH,
            agent=ScriptedAgentAdapter(response="请补充缺失信息。"),
            runs_root=runs_root,
        )

    assert list(runs_root.iterdir()) == []
