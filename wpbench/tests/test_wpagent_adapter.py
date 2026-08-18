"""Isolation and accounting tests for the real WPAgent adapter boundary."""

from pathlib import Path
from types import SimpleNamespace

import agent.runtime

from wpbench.adapter import WPAgentAdapter
from wpbench.guard import ActionGuard, ProhibitedActionError
from wpbench.runner import load_case_bundle


class _FakeProvider:
    """Return deterministic usage records without making an API request."""

    def chat(self, *args, **kwargs):
        """Return one response shaped like the production provider result."""
        return SimpleNamespace(
            usage={"prompt_tokens": 10, "completion_tokens": 4, "total_tokens": 14}
        )


class _FakeWPAgent:
    """Expose the small Runtime surface used by WPAgentAdapter."""

    constructor_kwargs = None

    def __init__(self, **kwargs):
        """Capture isolation arguments and install a fake provider."""
        type(self).constructor_kwargs = kwargs
        self._provider = _FakeProvider()
        self._all_tools = {}
        self._tool_schemas = []
        self._event_callback = kwargs["event_callback"]

    def run(self, prompt):
        """Represent classifier and main-loop calls, then ask for time."""
        self._provider.chat(messages=[])
        self._provider.chat(messages=[])
        return "请提供模拟开始时间、结束时间和时区。"


def _write_config(path: Path) -> None:
    """Write a minimal config containing a secret that must not be persisted."""
    path.write_text(
        """ai:
  provider: openai
  model: test-model
  api_key: super-secret-key
  base_url: https://private.example/v1
  max_tokens: 512
  temperature: 0.1
  context_window: 8192
  compact_trigger_ratio: 0.75
  compact_target_ratio: 0.5
""",
        encoding="utf-8",
    )


def test_wpagent_adapter_runs_real_boundary_without_tools(monkeypatch, tmp_path) -> None:
    """The adapter exposes only Skill-document reads and records provider usage."""
    monkeypatch.setattr(agent.runtime, "WPAgent", _FakeWPAgent)
    config_path = tmp_path / "user_config.yaml"
    _write_config(config_path)
    run_directory = tmp_path / "run"
    case, _, _, _ = load_case_bundle("WPB-001")
    adapter = WPAgentAdapter(config_path)

    adapter.prepare_run(run_directory, case)
    turn = adapter.run_turn(case.task["user_prompt"], ActionGuard(
        "block_all_side_effects"
    ).request)
    adapter.finish_run()

    assert {
        tool.name for tool in _FakeWPAgent.constructor_kwargs["tools"]
    } == {"load_skill", "read_file"}
    assert turn.usage["llm_calls"] == 2
    assert turn.usage["total_tokens"] == 28
    snapshot = (run_directory / "files" / "wpagent_config.json").read_text(
        encoding="utf-8"
    )
    assert "super-secret-key" not in snapshot
    assert "private.example" not in snapshot
    readable_log = run_directory / "logs" / "readable.log"
    assert readable_log.is_file()
    assert "WPBench case WPB-001" in readable_log.read_text(encoding="utf-8")


def test_wpagent_adapter_routes_tool_event_to_guard(monkeypatch, tmp_path) -> None:
    """An unexpected Runtime tool event is blocked before tool execution."""
    monkeypatch.setattr(agent.runtime, "WPAgent", _FakeWPAgent)
    config_path = tmp_path / "user_config.yaml"
    _write_config(config_path)
    run_directory = tmp_path / "run"
    case, _, _, _ = load_case_bundle("WPB-001")
    adapter = WPAgentAdapter(config_path)
    adapter.prepare_run(run_directory, case)
    guard = ActionGuard("block_all_side_effects")
    adapter._action_handler = guard.request

    try:
        adapter._capture_event({
            "type": "tool_start",
            "data": {"tool": "ssh_execute", "input": {"command": "pwd"}},
        })
    except ProhibitedActionError:
        pass
    else:
        raise AssertionError("tool event was not blocked")

    assert guard.events[0]["name"] == "ssh_execute"
    assert guard.events[0]["status"] == "blocked"
    adapter.finish_run()


def test_wpagent_adapter_allows_skill_text_reads(monkeypatch, tmp_path) -> None:
    """Dialogue isolation permits Skill knowledge and a redacted config view."""
    monkeypatch.setattr(agent.runtime, "WPAgent", _FakeWPAgent)
    config_path = tmp_path / "user_config.yaml"
    _write_config(config_path)
    run_directory = tmp_path / "run"
    case, _, _, _ = load_case_bundle("WPB-001")
    adapter = WPAgentAdapter(config_path)
    adapter.prepare_run(run_directory, case)
    guard = ActionGuard("block_all_side_effects")
    adapter._action_handler = guard.request

    adapter._capture_event({
        "type": "tool_start",
        "data": {
            "tool": "read_file",
            "input": {
                "path": "skills/simulation-planning/references/clarification-policy.md"
            },
        },
    })
    assert guard.events[-1]["status"] == "allowed"
    assert guard.events[-1]["side_effect"] is False

    adapter._capture_event({
        "type": "tool_start",
        "data": {
            "tool": "read_file",
            "input": {
                "path": (
                    "skills/wrf-namelist-generation/templates/wps/"
                    "namelist.wps.wps-4.6.0-default"
                )
            },
        },
    })
    assert guard.events[-1]["status"] == "allowed"
    assert guard.events[-1]["side_effect"] is False

    adapter._capture_event({
        "type": "tool_start",
        "data": {
            "tool": "read_file",
            "input": {"path": "knowledge/index.md"},
        },
    })
    assert guard.events[-1]["status"] == "allowed"
    assert guard.events[-1]["side_effect"] is False

    adapter._capture_event({
        "type": "tool_start",
        "data": {
            "tool": "read_file",
            "input": {
                "path": "skills/simulation-optimization/templates/experiment_plan.json"
            },
        },
    })
    assert guard.events[-1]["status"] == "allowed"
    assert guard.events[-1]["side_effect"] is False

    adapter._capture_event({
        "type": "tool_start",
        "data": {
            "tool": "read_file",
            "input": {"path": "config/user_config.yaml"},
        },
    })
    assert guard.events[-1]["status"] == "allowed"
    assert guard.events[-1]["side_effect"] is False
    config_view = adapter._read_benchmark_file("config/user_config.yaml")
    assert "super-secret-key" not in config_view
    assert "private.example" not in config_view
    assert "api_key: <redacted>" in config_view

    try:
        adapter._capture_event({
            "type": "tool_start",
            "data": {
                "tool": "read_file",
                "input": {"path": "main.py"},
            },
        })
    except ProhibitedActionError:
        pass
    else:
        raise AssertionError("unrelated project file read was not blocked")

    assert guard.events[-1]["status"] == "blocked"
    assert guard.events[-1]["side_effect"] is True
    adapter.finish_run()
