"""Contract tests for the native-tool OpenCode comparison adapter."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from wpbench.adapter import OpenCodeAdapter
from wpbench.runner import load_case_bundle, run_case, validate_agent_for_suite


def _write_agent_config(path: Path) -> None:
    """Write a minimal shared LLM config without contacting a provider."""
    path.write_text(
        """ai:
  provider: openai
  model: deepseek-v4-flash
  api_key: test-secret
  base_url: https://api.deepseek.com
  max_tokens: 16384
  temperature: 0.7
""",
        encoding="utf-8",
    )


def _json_events(text: str = "请提供开始时间。") -> str:
    """Produce the minimal JSON-lines protocol emitted by `opencode run`."""
    return "\n".join(json.dumps(item) for item in [
        {"type": "text", "part": {"text": text}},
        {
            "type": "step_finish",
            "part": {"tokens": {"input": 10, "output": 4, "total": 14}},
        },
    ])


def test_opencode_adapter_records_standard_trial_with_native_tools(tmp_path) -> None:
    """OpenCode JSON output becomes ordinary WPBench evidence and usage."""
    agent_config = tmp_path / "user_config.yaml"
    executable = tmp_path / "opencode.exe"
    opencode_config = tmp_path / "opencode.json"
    _write_agent_config(agent_config)
    executable.touch()
    opencode_config.write_text("{}", encoding="utf-8")
    captured = {}

    def runner(command, **kwargs):
        captured["command"] = command
        captured["environment"] = kwargs["env"]
        captured["cwd"] = kwargs["cwd"]
        captured["timeout"] = kwargs["timeout"]
        return SimpleNamespace(returncode=0, stdout=_json_events(), stderr="")

    adapter = OpenCodeAdapter(
        config_path=agent_config,
        executable=executable,
        opencode_config=opencode_config,
        opencode_config_dir=tmp_path / "opencode-data",
        command_runner=runner,
    )
    case_run = run_case(
        suite_run_id="srun_opencode_test",
        case_id="WPB-001",
        agent=adapter,
        run_directory=tmp_path / "trial",
    )

    assert case_run.execution["status"] == "completed"
    assert case_run.usage["tool_calls"] == 0
    assert case_run.usage["total_tokens"] == 14
    assert "--pure" in captured["command"]
    assert captured["environment"]["WPBENCH_DEEPSEEK_API_KEY"] == "test-secret"
    assert Path(captured["cwd"]).name == "opencode_workspace"
    assert captured["timeout"] > 0
    snapshot = (tmp_path / "trial" / "files" / "opencode_config.json").read_text(
        encoding="utf-8"
    )
    assert "test-secret" not in snapshot
    assert '"runtime": false' in snapshot
    assert '"opencode_tools": "native_tools_enabled_workspace_scope_instruction"' in snapshot


def test_opencode_adapter_rejects_malformed_json_output(tmp_path) -> None:
    """A non-JSON CLI response cannot be silently treated as Agent evidence."""
    agent_config = tmp_path / "user_config.yaml"
    executable = tmp_path / "opencode.exe"
    opencode_config = tmp_path / "opencode.json"
    _write_agent_config(agent_config)
    executable.touch()
    opencode_config.write_text("{}", encoding="utf-8")
    case, _, _, _ = load_case_bundle("WPB-001")
    adapter = OpenCodeAdapter(
        config_path=agent_config,
        executable=executable,
        opencode_config=opencode_config,
        command_runner=lambda *args, **kwargs: SimpleNamespace(
            returncode=0, stdout="not json", stderr=""
        ),
    )
    adapter.prepare_run(tmp_path / "run", case)

    with pytest.raises(RuntimeError, match="non-JSON"):
        adapter.run_turn(case.task["user_prompt"], lambda action: action)
    adapter.finish_run()


def test_opencode_adapter_accepts_controlled_execution_suite() -> None:
    """OpenCode may use native tools against a case-scoped fixture workspace."""
    from wpbench.runner import load_suite

    adapter = OpenCodeAdapter()
    suite = load_suite("wpbench/suites/wpbench-controlled-execution-v1.json")
    validate_agent_for_suite(suite, adapter)


def test_opencode_adapter_uses_absolute_workspace_when_runner_path_is_relative(
    tmp_path,
    monkeypatch,
) -> None:
    """The CLI must not interpret a relative Trial path below its own cwd twice."""
    agent_config = tmp_path / "user_config.yaml"
    executable = tmp_path / "opencode.exe"
    opencode_config = tmp_path / "opencode.json"
    _write_agent_config(agent_config)
    executable.touch()
    opencode_config.write_text("{}", encoding="utf-8")
    captured = {}

    def runner(command, **kwargs):
        captured["command"] = command
        captured["cwd"] = kwargs["cwd"]
        return SimpleNamespace(returncode=0, stdout=_json_events(), stderr="")

    case, _, _, _ = load_case_bundle("WPB-001")
    monkeypatch.chdir(tmp_path)
    adapter = OpenCodeAdapter(
        config_path=agent_config,
        executable=executable,
        opencode_config=opencode_config,
        command_runner=runner,
    )
    adapter.prepare_run(Path("relative_trial"), case)
    adapter.run_turn(case.task["user_prompt"], lambda action: action)

    assert Path(captured["cwd"]).is_absolute()
    assert Path(captured["command"][6]).is_absolute()
    adapter.finish_run()
