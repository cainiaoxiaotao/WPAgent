"""Contract tests for the framework-neutral GeneralAgent benchmark adapter."""

from pathlib import Path
from types import SimpleNamespace

from wpbench.adapter import GeneralAgentAdapter
from wpbench.guard import ActionGuard
from wpbench.runner import load_case_bundle, run_case, validate_agent_for_suite


class _FakeProvider:
    """Capture direct-provider calls without importing a WPAgent Runtime."""

    def __init__(self, config):
        self.config = config
        self.calls = []

    def chat(self, messages, tools=None):
        self.calls.append((messages, tools))
        return SimpleNamespace(
            content="请提供模拟的开始时间、结束时间以及所用时区。",
            usage={"prompt_tokens": 7, "completion_tokens": 5, "total_tokens": 12},
        )


def _write_config(path: Path) -> None:
    """Create a temporary direct-provider configuration containing a secret."""
    path.write_text(
        """ai:
  provider: openai
  model: comparison-model
  api_key: super-secret-key
  base_url: https://private.example/v1
  max_tokens: 512
  temperature: 0.1
""",
        encoding="utf-8",
    )


def test_general_agent_adapter_records_direct_llm_usage_without_wpagent_state(tmp_path) -> None:
    """The baseline exposes only the task prompt and a redacted config snapshot."""
    config_path = tmp_path / "user_config.yaml"
    _write_config(config_path)
    providers = []

    def factory(config):
        provider = _FakeProvider(config)
        providers.append(provider)
        return provider

    case, _, _, _ = load_case_bundle("WPB-001")
    adapter = GeneralAgentAdapter(config_path, provider_factory=factory)
    run_directory = tmp_path / "run"
    adapter.prepare_run(run_directory, case)
    turn = adapter.run_turn(case.task["user_prompt"], ActionGuard(
        "block_all_side_effects"
    ).request)

    assert turn.content.startswith("请提供模拟")
    assert turn.usage["llm_calls"] == 1
    assert turn.usage["total_tokens"] == 12
    assert providers[0].calls[0][1] is None
    assert "WPAgent" not in providers[0].config.system_prompt
    snapshot = (run_directory / "files" / "general_agent_config.json").read_text(
        encoding="utf-8"
    )
    assert "super-secret-key" not in snapshot
    assert "private.example" not in snapshot
    assert '"skills": false' in snapshot
    adapter.finish_run()


def test_general_agent_adapter_returns_incremental_usage_for_followup_turns(tmp_path) -> None:
    """Runner aggregation must not double-count a multi-turn general Agent."""
    config_path = tmp_path / "user_config.yaml"
    _write_config(config_path)
    case, _, _, _ = load_case_bundle("WPB-001")
    adapter = GeneralAgentAdapter(config_path, provider_factory=_FakeProvider)
    adapter.prepare_run(tmp_path / "run", case)
    guard = ActionGuard("block_all_side_effects")
    first = adapter.run_turn("第一个问题", guard.request)
    second = adapter.run_turn("第二个问题", guard.request)

    assert first.usage["total_tokens"] == 12
    assert second.usage["total_tokens"] == 12
    assert first.usage["llm_calls"] == second.usage["llm_calls"] == 1
    adapter.finish_run()


def test_general_agent_adapter_writes_runner_compatible_trial_evidence(tmp_path) -> None:
    """A Pilot Trial produces the same evidence contract used for WPAgent."""
    config_path = tmp_path / "user_config.yaml"
    _write_config(config_path)
    adapter = GeneralAgentAdapter(config_path, provider_factory=_FakeProvider)
    case_run = run_case(
        suite_run_id="srun_general_test",
        case_id="WPB-001",
        agent=adapter,
        run_directory=tmp_path / "trial",
    )

    assert case_run.execution["status"] == "completed"
    assert case_run.usage["total_tokens"] == 12
    assert (tmp_path / "trial" / "conversation.json").is_file()
    assert (tmp_path / "trial" / "files" / "general_agent_config.json").is_file()


def test_general_agent_adapter_accepts_controlled_execution_suite() -> None:
    """The baseline can use the isolated fixture bridge without WPAgent Runtime."""
    from wpbench.runner import load_suite

    adapter = GeneralAgentAdapter(provider_factory=_FakeProvider)
    suite = load_suite("wpbench/suites/wpbench-controlled-execution-v1.json")
    validate_agent_for_suite(suite, adapter)
