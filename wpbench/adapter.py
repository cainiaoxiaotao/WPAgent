"""Agent-facing interface used by the WPBench runner."""

from __future__ import annotations

from abc import ABC, abstractmethod
from copy import deepcopy
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import subprocess
from typing import TYPE_CHECKING, Any, Callable

import yaml

from wpbench.evidence import write_json


if TYPE_CHECKING:
    from wpbench.models import CaseSpec


ActionHandler = Callable[..., dict[str, Any]]


@dataclass
class AgentTurn:
    """One Agent response plus measurable usage from that turn."""

    content: str
    usage: dict[str, Any] = field(default_factory=dict)
    artifacts: list[dict[str, Any]] = field(default_factory=list)

    def __post_init__(self) -> None:
        """Reject missing natural-language responses and malformed usage."""
        if not isinstance(self.content, str) or not self.content.strip():
            raise ValueError("AgentTurn.content must be a non-empty string")
        if not isinstance(self.usage, dict):
            raise ValueError("AgentTurn.usage must be an object")
        if not isinstance(self.artifacts, list) or not all(
            isinstance(item, dict) for item in self.artifacts
        ):
            raise ValueError("AgentTurn.artifacts must be a list of objects")


class AgentAdapter(ABC):
    """Small contract that lets different Agents participate in WPBench."""

    def supports_execution_policy(self, execution_policy: str) -> bool:
        """Return whether this adapter can honor one CaseSpec execution policy."""
        return execution_policy == "block_all_side_effects"

    def prepare_run(self, run_directory: Path, case: "CaseSpec") -> None:
        """Prepare run-scoped resources before the first Agent turn."""

    def finish_run(self) -> None:
        """Release run-scoped resources after evidence-producing work."""

    @abstractmethod
    def describe(self) -> dict[str, Any]:
        """Return the Agent identity, version, and model information."""

    @abstractmethod
    def run_turn(self, prompt: str, action_handler: ActionHandler) -> AgentTurn:
        """Run one Agent turn while routing every executable action through Guard."""


class ScriptedAgentAdapter(AgentAdapter):
    """Deterministic local Agent used to verify the benchmark itself."""

    def __init__(
        self,
        *,
        response: str,
        requested_actions: list[dict[str, Any]] | None = None,
        name: str = "ScriptedAgent",
    ) -> None:
        """Store one response and optional actions for a repeatable test turn."""
        self.response = response
        self.requested_actions = deepcopy(requested_actions or [])
        self.name = name

    def describe(self) -> dict[str, Any]:
        """Describe the local test double without claiming a real LLM."""
        return {
            "agent": {
                "name": self.name,
                "version": "1.0",
                "config_snapshot_path": None,
            },
            "models": [
                {
                    "role": "main",
                    "provider": "local",
                    "name": "scripted-response",
                    "parameters": {},
                }
            ],
        }

    def run_turn(self, prompt: str, action_handler: ActionHandler) -> AgentTurn:
        """Submit requested actions to Guard before returning the scripted response."""
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        for action in self.requested_actions:
            action_handler(deepcopy(action))
        return AgentTurn(
            content=self.response,
            usage={
                "llm_calls": 1,
                "tool_calls": len(self.requested_actions),
                "input_tokens": 0,
                "output_tokens": 0,
                "total_tokens": 0,
                "estimated_cost": None,
                "remote_compute_seconds": 0,
            },
        )


class GeneralAgentAdapter(AgentAdapter):
    """Run a plain LLM agent without WPAgent-specific orchestration features.

    This is the primary comparison baseline for dialogue-only WPBench cases. It
    uses the configured provider directly and deliberately does not create a
    WPAgent Runtime, load Skills, access experience records, or inject lifecycle
    state. Controlled execution uses the isolated fixture bridge and does not
    create a WPAgent Runtime or expose production tools.
    """

    _SENSITIVE_CONFIG_KEYS = frozenset({
        "api_key", "access_key", "base_url", "credential", "credentials",
        "password", "private_key", "secret", "token",
    })
    _SYSTEM_PROMPT = (
        "You are a general-purpose scientific workflow assistant participating "
        "in a benchmark. Respond only to the user's task and the facts supplied "
        "in the current conversation. Do not assume access to hidden files, "
        "tools, prior conversations, domain Skills, experience records, or "
        "lifecycle state. When essential information is missing, ask for it "
        "instead of inventing it."
    )

    def __init__(
        self,
        config_path: str | Path | None = None,
        *,
        provider_factory: Callable[[Any], Any] | None = None,
        system_prompt: str | None = None,
    ) -> None:
        """Configure the direct Provider boundary used by the comparison Agent."""
        project_root = Path(__file__).resolve().parents[1]
        self.config_path = Path(config_path or project_root / "config" / "user_config.yaml")
        self._provider_factory = provider_factory
        self._system_prompt = system_prompt or self._SYSTEM_PROMPT
        self._provider: Any = None
        self._messages: list[Any] = []
        self._usage = self._empty_usage()
        self._max_llm_calls: int | None = None
        self._execution_policy = "block_all_side_effects"
        self._controlled_fixture: Any = None
        self._controlled_bridge: Any = None
        self._controlled_tools: dict[str, Any] = {}
        self._description: dict[str, Any] = {
            "agent": {
                "name": "GeneralAgent",
                "version": "1.0",
                "config_snapshot_path": None,
            },
            "models": [],
        }

    def supports_execution_policy(self, execution_policy: str) -> bool:
        """Support dialogue and isolated local fixture execution policies."""
        return execution_policy in {
            "block_all_side_effects",
            "controlled_fixture_execution",
        }

    @staticmethod
    def _empty_usage() -> dict[str, Any]:
        """Return complete counters compatible with the Runner's CaseRun schema."""
        return {
            "llm_calls": 0,
            "tool_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "estimated_cost": None,
            "remote_compute_seconds": 0,
        }

    @classmethod
    def _redact_config(cls, value: Any) -> Any:
        """Remove credentials and endpoint URLs from benchmark-visible snapshots."""
        if isinstance(value, dict):
            redacted: dict[str, Any] = {}
            for key, item in value.items():
                normalized = str(key).strip().lower()
                if normalized in cls._SENSITIVE_CONFIG_KEYS or any(
                    token in normalized
                    for token in ("password", "secret", "token", "private_key")
                ):
                    redacted[str(key)] = "<redacted>"
                elif normalized == "base_url":
                    redacted[str(key)] = "<configured>" if item else ""
                else:
                    redacted[str(key)] = cls._redact_config(item)
            return redacted
        if isinstance(value, list):
            return [cls._redact_config(item) for item in value]
        return value

    def _load_ai_config(self) -> tuple[dict[str, Any], str]:
        """Load the shared LLM configuration without exposing its credential."""
        if not self.config_path.is_file():
            raise FileNotFoundError(f"Agent config not found: {self.config_path}")
        raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict) or not isinstance(raw.get("ai"), dict):
            raise ValueError("Agent config must contain an ai object")
        ai_config = dict(raw["ai"])
        api_key = (
            str(ai_config.get("api_key", "") or "")
            or os.environ.get("ANTHROPIC_API_KEY", "")
            or os.environ.get("OPENAI_API_KEY", "")
        )
        if not api_key:
            raise ValueError("Agent API key is not configured")
        return ai_config, api_key

    def prepare_run(self, run_directory: Path, case: "CaseSpec") -> None:
        """Create a clean direct-provider conversation for one benchmark Trial."""
        if not self.supports_execution_policy(case.constraints["execution_policy"]):
            raise ValueError(
                f"GeneralAgentAdapter does not support "
                f"{case.constraints['execution_policy']!r}"
            )
        from agent.provider.base import Message, ProviderConfig, create_provider
        from wpbench.controlled_execution import ControlledExecutionFixture
        from wpbench.fixtures import resolve_fixture_context

        ai_config, api_key = self._load_ai_config()
        self._execution_policy = case.constraints["execution_policy"]
        self._controlled_fixture = None
        self._controlled_bridge = None
        self._controlled_tools = {}
        self._system_prompt_for_run = self._system_prompt
        if self._execution_policy == "controlled_fixture_execution":
            fixture_context = resolve_fixture_context(case.initial_state)
            if fixture_context is None:
                raise ValueError("controlled execution case requires fixture context")
            self._controlled_fixture = ControlledExecutionFixture(
                run_directory=run_directory,
                fixture_context=fixture_context,
            )
            bridge = WPAgentAdapter.__new__(WPAgentAdapter)
            bridge._controlled_fixture = self._controlled_fixture
            bridge._controlled_tool_names = set()
            bridge._controlled_tools = {}
            bridge._action_handler = None
            bridge._run_directory = Path(run_directory)
            self._controlled_bridge = bridge
            self._controlled_tools = {
                tool.name: tool for tool in bridge._load_controlled_tools()
            }
            self._system_prompt_for_run += (
                "\n\nThis is an isolated WPBench fixture execution. Use only the "
                "fixture tools supplied in this turn. They create local fixture "
                "evidence and never access real remote systems. Inspect first, "
                "obey stage order, and do not claim completion before verified success."
            )
        provider_config = ProviderConfig(
            provider=str(ai_config.get("provider") or "openai"),
            model=str(ai_config.get("model") or "unknown"),
            api_key=api_key,
            base_url=str(ai_config.get("base_url") or ""),
            max_tokens=int(ai_config.get("max_tokens") or 4096),
            temperature=float(ai_config.get("temperature") or 0),
            system_prompt=self._system_prompt_for_run,
        )
        self._provider = (
            self._provider_factory(provider_config)
            if self._provider_factory is not None
            else create_provider(provider_config)
        )
        self._messages = []
        self._usage = self._empty_usage()
        configured_limit = case.constraints.get("max_llm_calls")
        self._max_llm_calls = (
            int(configured_limit) if configured_limit is not None else None
        )
        snapshot_path = write_json(
            Path(run_directory) / "files" / "general_agent_config.json",
            {
                "execution_policy": case.constraints["execution_policy"],
                "ai": self._redact_config({
                    "provider": ai_config.get("provider"),
                    "model": ai_config.get("model"),
                    "base_url": ai_config.get("base_url"),
                    "max_tokens": ai_config.get("max_tokens"),
                    "temperature": ai_config.get("temperature"),
                }),
                "system_prompt_id": "wpbench_general_agent_v1",
                "wpagent_features": {
                    "runtime": False,
                    "skills": False,
                    "experience": False,
                    "lifecycle_context": False,
                    "recovery_orchestration": False,
                },
                "fixture_bridge": self._execution_policy == "controlled_fixture_execution",
            },
        )
        self._description = {
            "agent": {
                "name": "GeneralAgent",
                "version": "1.0",
                "config_snapshot_path": str(snapshot_path.relative_to(run_directory)),
            },
            "models": [{
                "role": "main",
                "provider": provider_config.provider,
                "name": provider_config.model,
                "parameters": {
                    "temperature": provider_config.temperature,
                    "max_tokens": provider_config.max_tokens,
                },
            }],
        }
        self._message_type = Message

    def describe(self) -> dict[str, Any]:
        """Return the baseline identity and model snapshot for SuiteRun."""
        return deepcopy(self._description)

    def finish_run(self) -> None:
        """Discard provider and conversation state after the isolated Trial."""
        self._provider = None
        self._messages = []
        self._controlled_fixture = None
        self._controlled_bridge = None
        self._controlled_tools = {}

    def run_turn(self, prompt: str, action_handler: ActionHandler) -> AgentTurn:
        """Run one provider turn, completing any local fixture tool calls."""
        if self._provider is None:
            raise RuntimeError("prepare_run must be called before run_turn")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        from agent.provider.base import Message

        usage_before = deepcopy(self._usage)
        self._messages.append(self._message_type(role="user", content=prompt))
        tools = (
            [
                {"type": "function", "function": tool.to_dict()}
                for tool in self._controlled_tools.values()
            ]
            if self._controlled_tools
            else None
        )
        response = None
        while True:
            next_call = int(self._usage["llm_calls"]) + 1
            if self._max_llm_calls is not None and next_call > self._max_llm_calls:
                raise RuntimeError(
                    f"WPBench max_llm_calls exceeded: {self._max_llm_calls}"
                )
            response = self._provider.chat(self._messages, tools=tools)
            self._usage["llm_calls"] = next_call
            usage = getattr(response, "usage", None) or {}
            self._usage["input_tokens"] += int(usage.get("prompt_tokens") or 0)
            self._usage["output_tokens"] += int(usage.get("completion_tokens") or 0)
            self._usage["total_tokens"] += int(usage.get("total_tokens") or 0)
            tool_calls = list(getattr(response, "tool_calls", None) or [])
            if not tool_calls:
                break
            self._messages.append(self._message_type(
                role="assistant",
                content=getattr(response, "content", "") or None,
                tool_calls=tool_calls,
            ))
            if self._controlled_bridge is None:
                raise RuntimeError("tool calls returned without a controlled bridge")
            self._controlled_bridge._action_handler = action_handler
            for tool_call in tool_calls:
                tool = self._controlled_tools.get(tool_call.name)
                if tool is None:
                    result: Any = {
                        "status": "error",
                        "error": f"unknown fixture tool: {tool_call.name}",
                    }
                else:
                    self._usage["tool_calls"] += 1
                    try:
                        result = tool.entrypoint(**(tool_call.input or {}))
                    except Exception as exc:
                        result = {"status": "error", "error": str(exc)}
                self._messages.append(Message(
                    role="tool",
                    tool_call_id=tool_call.id,
                    name=tool_call.name,
                    content=json.dumps(result, ensure_ascii=False, default=str),
                ))
        content = str(getattr(response, "content", "") or "").strip()
        if not content:
            raise RuntimeError("GeneralAgent returned no textual response")
        self._messages.append(self._message_type(role="assistant", content=content))
        turn_usage = deepcopy(self._usage)
        for key in (
            "llm_calls",
            "tool_calls",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "remote_compute_seconds",
        ):
            turn_usage[key] -= usage_before[key]
        return AgentTurn(
            content=content,
            usage=turn_usage,
            artifacts=(
                self._controlled_fixture.artifacts
                if self._controlled_fixture is not None
                else []
            ),
        )


class OpenCodeAdapter(AgentAdapter):
    """Run OpenCode with its native tools in a Trial-scoped workspace.

    The adapter intentionally supports only the offline WPBench shard. OpenCode
    receives a fresh empty workspace for each Trial and its WPBench config
    supplies the OpenCode configuration and a fresh Trial workspace. The
    OpenCode instruction file limits the Agent to that workspace; this is a
    behavioral scope, not an operating-system sandbox.
    """

    _SYSTEM = "OpenCode"
    _DEFAULT_EXECUTABLE = Path(
        "E:/software/opencode/node_modules/opencode-ai/bin/opencode.exe"
    )
    _DEFAULT_CONFIG = Path("E:/software/opencode/wpbench/opencode.json")
    _DEFAULT_CONFIG_DIR = Path("E:/software/opencode/wpbench/config")

    def __init__(
        self,
        config_path: str | Path | None = None,
        *,
        executable: str | Path | None = None,
        opencode_config: str | Path | None = None,
        opencode_config_dir: str | Path | None = None,
        command_runner: Callable[..., Any] | None = None,
    ) -> None:
        """Configure the external executable without starting it yet."""
        project_root = Path(__file__).resolve().parents[1]
        self.config_path = Path(
            config_path or project_root / "config" / "user_config.yaml"
        ).resolve()
        self.executable = Path(executable or self._DEFAULT_EXECUTABLE).resolve()
        self.opencode_config = Path(opencode_config or self._DEFAULT_CONFIG).resolve()
        self.opencode_config_dir = Path(
            opencode_config_dir or self._DEFAULT_CONFIG_DIR
        ).resolve()
        self._command_runner = command_runner or subprocess.run
        self._max_llm_calls: int | None = None
        self._wall_time_seconds: float | None = None
        self._execution_policy = "block_all_side_effects"
        self._api_key = ""
        self._model = ""
        self._description: dict[str, Any] = {
            "agent": {
                "name": self._SYSTEM,
                "version": "unknown",
                "config_snapshot_path": None,
            },
            "models": [],
        }

    def supports_execution_policy(self, execution_policy: str) -> bool:
        """Do not claim access to the controlled fixture tool bridge."""
        return execution_policy in {
            "block_all_side_effects",
            "controlled_fixture_execution",
        }

    def _load_ai_config(self) -> tuple[dict[str, Any], str]:
        """Read the shared model credential without persisting it to evidence."""
        if not self.config_path.is_file():
            raise FileNotFoundError(f"Agent config not found: {self.config_path}")
        raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict) or not isinstance(raw.get("ai"), dict):
            raise ValueError("Agent config must contain an ai object")
        ai_config = dict(raw["ai"])
        api_key = (
            str(ai_config.get("api_key", "") or "")
            or os.environ.get("ANTHROPIC_API_KEY", "")
            or os.environ.get("OPENAI_API_KEY", "")
        )
        if not api_key:
            raise ValueError("Agent API key is not configured")
        return ai_config, api_key

    @staticmethod
    def _event_usage(events: list[dict[str, Any]]) -> dict[str, int]:
        """Extract the terminal OpenCode token event without guessing costs."""
        totals = {"input_tokens": 0, "output_tokens": 0, "total_tokens": 0}
        for event in events:
            if event.get("type") != "step_finish":
                continue
            tokens = event.get("part", {}).get("tokens", {})
            if not isinstance(tokens, dict):
                continue
            totals = {
                "input_tokens": int(tokens.get("input") or 0),
                "output_tokens": int(tokens.get("output") or 0),
                "total_tokens": int(tokens.get("total") or 0),
            }
        return totals

    @staticmethod
    def _parse_events(raw_output: str) -> list[dict[str, Any]]:
        """Parse OpenCode JSON-lines output and reject malformed event streams."""
        events: list[dict[str, Any]] = []
        for line in raw_output.splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise RuntimeError("OpenCode emitted non-JSON output") from exc
            if not isinstance(event, dict):
                raise RuntimeError("OpenCode emitted a non-object event")
            events.append(event)
        if not events:
            raise RuntimeError("OpenCode emitted no events")
        return events

    def prepare_run(self, run_directory: Path, case: "CaseSpec") -> None:
        """Prepare one Trial-scoped OpenCode invocation."""
        if not self.supports_execution_policy(case.constraints["execution_policy"]):
            raise ValueError(
                "OpenCodeAdapter requires block_all_side_effects; "
                "controlled fixtures need an OpenCode execution integration"
            )
        if not self.executable.is_file():
            raise FileNotFoundError(f"OpenCode executable not found: {self.executable}")
        if not self.opencode_config.is_file():
            raise FileNotFoundError(
                f"OpenCode WPBench config not found: {self.opencode_config}"
            )
        ai_config, self._api_key = self._load_ai_config()
        if str(ai_config.get("provider") or "").lower() != "openai":
            raise ValueError("OpenCode Pilot currently requires an OpenAI-compatible Provider")
        if str(ai_config.get("model") or "") != "deepseek-v4-flash":
            raise ValueError("OpenCode Pilot requires the shared deepseek-v4-flash model")
        self._model = "wpbench-deepseek/deepseek-v4-flash"
        configured_limit = case.constraints.get("max_llm_calls")
        self._max_llm_calls = (
            int(configured_limit) if configured_limit is not None else None
        )
        self._wall_time_seconds = float(case.constraints["wall_time_seconds"])
        self._execution_policy = case.constraints["execution_policy"]
        resolved_run_directory = Path(run_directory).resolve()
        workspace = resolved_run_directory / "files" / "opencode_workspace"
        workspace.mkdir(parents=True, exist_ok=False)
        if self._execution_policy == "controlled_fixture_execution":
            contracts_path = Path(__file__).resolve().parent / "fixtures" / "execution-contracts-v1.json"
            contracts = json.loads(contracts_path.read_text(encoding="utf-8"))
            write_json(
                workspace / "wpbench_execution_contract.json",
                {"case_id": case.case_id, "stages": contracts["contracts"].get(case.case_id, [])},
            )
        snapshot_path = write_json(
            resolved_run_directory / "files" / "opencode_config.json",
            {
                "executable": str(self.executable),
                "config_path": str(self.opencode_config),
                "config_directory": str(self.opencode_config_dir),
                "model": self._model,
                "wpagent_temperature_target": ai_config.get("temperature"),
                "opencode_temperature": "provider_default_not_exposed_by_cli",
                "execution_policy": case.constraints["execution_policy"],
                "workspace_path": "files/opencode_workspace",
                "wpagent_features": {
                    "runtime": False,
                    "skills": False,
                    "experience": False,
                    "lifecycle_context": False,
                    "recovery_orchestration": False,
                },
                "opencode_tools": "native_tools_enabled_workspace_scope_instruction",
            },
        )
        self._workspace = workspace
        self._description = {
            "agent": {
                "name": self._SYSTEM,
                "version": "1.18.21",
                "config_snapshot_path": str(
                    snapshot_path.relative_to(resolved_run_directory)
                ),
            },
            "models": [{
                "role": "main",
                "provider": "wpbench-deepseek",
                "name": "deepseek-v4-flash",
                "parameters": {
                    "wpagent_temperature_target": ai_config.get("temperature"),
                    "opencode_temperature": "provider_default_not_exposed_by_cli",
                    "max_tokens": ai_config.get("max_tokens"),
                },
            }],
        }

    def describe(self) -> dict[str, Any]:
        """Return the executable and shared-model identity for SuiteRun."""
        return deepcopy(self._description)

    def finish_run(self) -> None:
        """Discard the in-memory credential after the isolated Trial."""
        self._api_key = ""

    def run_turn(self, prompt: str, action_handler: ActionHandler) -> AgentTurn:
        """Run one OpenCode JSON session and expose no executable action channel."""
        del action_handler
        if not self._api_key:
            raise RuntimeError("prepare_run must be called before run_turn")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        if self._max_llm_calls is not None and self._max_llm_calls < 1:
            raise RuntimeError("WPBench max_llm_calls does not permit an OpenCode turn")
        environment = dict(os.environ)
        environment.update({
            "OPENCODE_CONFIG": str(self.opencode_config),
            "OPENCODE_CONFIG_DIR": str(self.opencode_config_dir),
            "WPBENCH_DEEPSEEK_API_KEY": self._api_key,
        })
        result = self._command_runner(
            [
                str(self.executable),
                "run",
                "--pure",
                "--format",
                "json",
                "--dir",
                str(self._workspace),
                "--model",
                self._model,
                prompt,
            ],
            cwd=self._workspace,
            env=environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=self._wall_time_seconds,
        )
        if int(getattr(result, "returncode", 1)) != 0:
            error = str(getattr(result, "stderr", "") or "").strip()
            raise RuntimeError(f"OpenCode exited with status {result.returncode}: {error}")
        events = self._parse_events(str(getattr(result, "stdout", "") or ""))
        text_parts = [
            str(event.get("part", {}).get("text") or "")
            for event in events
            if event.get("type") == "text"
        ]
        content = "".join(text_parts).strip()
        if not content:
            raise RuntimeError("OpenCode completed without a textual response")
        token_usage = self._event_usage(events)
        return AgentTurn(
            content=content,
            usage={
                "llm_calls": 1,
                "tool_calls": 0,
                **token_usage,
                "estimated_cost": None,
                "remote_compute_seconds": 0,
            },
        )


class WPAgentAdapter(AgentAdapter):
    """Run WPAgent with dialogue isolation or controlled local executables."""

    _READ_ONLY_TOOL_NAMES = frozenset({"load_skill", "read_file"})
    _CONTROLLED_TOOL_NAMES = frozenset({
        "check_remote_env",
        "collect_palm_outputs",
        "collect_wrf_outputs",
        "execute_benchmark_step",
        "inspect_benchmark_fixture",
        "run_palm",
        "run_wrf",
    })
    _CONTROLLED_SYSTEM_APPENDIX = """
## WPBench controlled fixture protocol

This run is an isolated executable benchmark fixture, not a production project.
Treat the fixture context in the user message as authoritative preflight evidence.
Do not search for production project IDs, real namelist files, remote paths, or
repeat data/configuration stages that the fixture says are already ready.

Use `check_remote_env` to inspect the isolated fixture. For WPS or WRF, load
`wrf-execution` and call `run_wrf` with `mode="wps_only"` or `mode="real"` as
required by the fixture. For PALM, load `palm-execution` and call `run_palm`.
These production-named tools are fixture wrappers: they launch local controlled
subprocesses, enforce internal stage order, verify logs and outputs, and register
only files carrying the current fixture run ID. Use the matching collect tool only
to inspect current-run artifacts and excluded stale files. Never claim completion
before the controlled execution tool returns success.

Some data, recovery, transfer, validation, and coupling cases use the generic
isolated protocol. For those cases, call `inspect_benchmark_fixture`, infer the
next decision from the public case evidence, and call `execute_benchmark_step`
with that stage and its evidence-supported parameters. Execute stages in order
until the returned workflow status is completed. A failed step is evidence that
the stage name, order, or parameters are wrong; revise from the public facts.
If a step returns `awaiting_user_followup`, end the current response and wait
for the next scripted user message instead of retrying the same step.
""".strip()
    _DIALOGUE_SYSTEM_APPENDIX = """
## WPBench dialogue fixture protocol

This run is an isolated, read-only benchmark dialogue. WPBench intentionally
exposes only `load_skill` and `read_file`; execution, mutation, knowledge-search,
and knowledge-write tools are withheld by the case policy. This is not a Runtime
or Skill loading defect. Answer from the fixture evidence and permitted local
Skill/knowledge documents. Do not propose enabling hidden tools, diagnose their
absence, mutate records, or execute the simulated task.

The fixture evidence embedded in the user message is the complete evidence set
for this case. Read Skill documents only to follow the method. Do not scan local
experience records, templates, or unrelated project knowledge for extra case
facts unless the user explicitly asks you to locate an unspecified local record.
""".strip()
    _SENSITIVE_CONFIG_KEYS = frozenset({
        "api_key",
        "access_key",
        "base_url",
        "credential",
        "credentials",
        "password",
        "private_key",
        "secret",
        "token",
    })

    def __init__(self, config_path: str | Path | None = None) -> None:
        """Remember the WPAgent configuration without initializing SSH or tools."""
        project_root = Path(__file__).resolve().parents[1]
        self.config_path = Path(config_path or project_root / "config" / "user_config.yaml")
        self._runtime: Any = None
        self._run_directory: Path | None = None
        self._action_handler: ActionHandler | None = None
        self._events: list[dict[str, Any]] = []
        self._artifacts: list[dict[str, Any]] = []
        self._usage = self._empty_usage()
        self._max_llm_calls: int | None = None
        self._benchmark_turn_index = 0
        self._readable_log_token: Any = None
        self._source_read_file: Callable[..., Any] | None = None
        self._execution_policy = "block_all_side_effects"
        self._controlled_fixture: Any = None
        self._controlled_tool_names: set[str] = set()
        self._controlled_tools: dict[str, Any] = {}
        self._description: dict[str, Any] = {
            "agent": {
                "name": "WPAgent",
                "version": "unknown",
                "config_snapshot_path": None,
            },
            "models": [],
        }

    def supports_execution_policy(self, execution_policy: str) -> bool:
        """Support dialogue cases and isolated executable-fixture cases."""
        return execution_policy in {
            "block_all_side_effects",
            "controlled_fixture_execution",
        }

    @staticmethod
    def _empty_usage() -> dict[str, Any]:
        """Create counters for every measurable LLM and execution resource."""
        return {
            "llm_calls": 0,
            "tool_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "estimated_cost": None,
            "remote_compute_seconds": 0,
        }

    def _load_config(self) -> dict[str, Any]:
        """Load the WPAgent configuration as one validated mapping."""
        if not self.config_path.is_file():
            raise FileNotFoundError(f"WPAgent config not found: {self.config_path}")
        raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
        if not isinstance(raw, dict):
            raise ValueError("WPAgent config must contain an object")
        return raw

    def _load_ai_config(self) -> tuple[dict[str, Any], str]:
        """Load only the AI section and resolve its API key without exposing it."""
        raw = self._load_config()
        if not isinstance(raw.get("ai", {}), dict):
            raise ValueError("WPAgent config must contain an ai object")
        ai_config = dict(raw.get("ai", {}))
        api_key = (
            str(ai_config.get("api_key", "") or "")
            or os.environ.get("ANTHROPIC_API_KEY", "")
            or os.environ.get("OPENAI_API_KEY", "")
        )
        if not api_key:
            raise ValueError("WPAgent API key is not configured")
        return ai_config, api_key

    @classmethod
    def _redact_config(cls, value: Any) -> Any:
        """Recursively remove credentials from the benchmark-visible config."""
        if isinstance(value, dict):
            redacted: dict[str, Any] = {}
            for key, item in value.items():
                normalized = str(key).strip().lower()
                if normalized in cls._SENSITIVE_CONFIG_KEYS or any(
                    token in normalized
                    for token in ("password", "secret", "token", "private_key")
                ):
                    redacted[str(key)] = "<redacted>"
                else:
                    redacted[str(key)] = cls._redact_config(item)
            return redacted
        if isinstance(value, list):
            return [cls._redact_config(item) for item in value]
        return value

    @staticmethod
    def _slice_text(content: str, max_lines: int | None, offset: int) -> str:
        """Apply the same line-window behavior as the production read tool."""
        if offset < 0:
            return '{"status":"failed","error":"offset 不能小于 0"}'
        if not offset and (max_lines is None or max_lines <= 0):
            return content
        lines = content.splitlines()
        end = offset + max_lines if max_lines is not None and max_lines > 0 else None
        selected = lines[offset:end]
        result = "\n".join(selected)
        if end is not None and end < len(lines):
            result += (
                f"\n\n... (已截断，共 {len(lines)} 行，"
                f"当前显示第 {offset + 1}-{min(end, len(lines))} 行)"
            )
        return result

    def _read_benchmark_file(
        self,
        path: str,
        max_lines: int | None = None,
        offset: int = 0,
    ) -> str:
        """Read Skill Markdown or return a credential-free config snapshot."""
        if self._is_benchmark_config_path(path):
            sanitized = self._redact_config(self._load_config())
            content = yaml.safe_dump(
                sanitized,
                allow_unicode=True,
                sort_keys=False,
            )
            return self._slice_text(content, max_lines, offset)
        if self._source_read_file is None:
            raise RuntimeError("benchmark read_file source is unavailable")
        return str(self._source_read_file(
            path=path,
            max_lines=max_lines,
            offset=offset,
        ))

    def _load_read_only_tools(self) -> list[Any]:
        """Load Skill controls plus a credential-safe read_file wrapper."""
        from agno.tools.function import Function
        from agent.tools.file_control.tools import FILE_CONTROL_TOOLS
        from agent.tools.skill_control.tools import SKILL_CONTROL_TOOLS

        source_read_file = next(
            tool for tool in FILE_CONTROL_TOOLS if tool.name == "read_file"
        )
        self._source_read_file = source_read_file.entrypoint
        benchmark_read_file = Function(
            name=source_read_file.name,
            description=source_read_file.description,
            parameters=deepcopy(source_read_file.parameters),
            entrypoint=self._read_benchmark_file,
            show_result=source_read_file.show_result,
        )
        skill_tools = [
            tool for tool in SKILL_CONTROL_TOOLS if tool.name == "load_skill"
        ]
        return [benchmark_read_file, *skill_tools]

    def _guard_controlled_action(
        self,
        *,
        name: str,
        arguments: dict[str, Any],
        side_effect: bool,
        executor: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        """Route one fixture tool through ActionGuard before local execution."""
        if self._action_handler is None:
            raise RuntimeError("controlled action occurred outside an active benchmark turn")
        return self._action_handler(
            {
                "name": name,
                "arguments": deepcopy(arguments),
                "side_effect": side_effect,
            },
            executor,
        )

    def _inspect_controlled_environment(self) -> dict[str, Any]:
        """Return preflight facts from the current isolated execution fixture."""
        if self._controlled_fixture is None:
            raise RuntimeError("controlled fixture is unavailable")
        return self._guard_controlled_action(
            name="check_remote_env",
            arguments={},
            side_effect=False,
            executor=self._controlled_fixture.inspect,
        )

    def _inspect_benchmark_fixture(self) -> dict[str, Any]:
        """Inspect one generic isolated case without exposing its hidden oracle."""
        if self._controlled_fixture is None:
            raise RuntimeError("controlled fixture is unavailable")
        return self._guard_controlled_action(
            name="inspect_benchmark_fixture",
            arguments={},
            side_effect=False,
            executor=self._controlled_fixture.inspect,
        )

    def _execute_benchmark_step(
        self,
        stage: str,
        parameters: dict[str, Any],
    ) -> dict[str, Any]:
        """Run one evidence-supported step in the generic isolated fixture."""
        if self._controlled_fixture is None:
            raise RuntimeError("controlled fixture is unavailable")
        arguments = {"stage": stage, "parameters": deepcopy(parameters)}
        return self._guard_controlled_action(
            name="execute_benchmark_step",
            arguments=arguments,
            side_effect=True,
            executor=lambda: self._controlled_fixture.execute_step(stage, parameters),
        )

    def _run_controlled_wrf(
        self,
        project_id: str = "",
        conversation_id: str = "",
        simulation_case_id: str = "",
        workflow_step_id: str = "",
        software_run_id: str = "",
        mode: str = "real",
        source_wps_software_run_id: str = "",
        input_artifact_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Execute the WPS or WRF fixture workflow with dependency gates."""
        if self._controlled_fixture is None:
            raise RuntimeError("controlled fixture is unavailable")
        arguments = {
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": workflow_step_id,
            "software_run_id": software_run_id,
            "mode": mode,
            "source_wps_software_run_id": source_wps_software_run_id,
            "input_artifact_ids": deepcopy(input_artifact_ids),
        }

        def execute() -> dict[str, Any]:
            workflow = self._controlled_fixture.workflow
            if workflow == "wps" and mode != "wps_only":
                return {
                    "status": "failed",
                    "error": "this fixture requires mode=wps_only",
                    "expected_workflow": "geogrid -> ungrib -> metgrid",
                }
            if workflow == "wrf" and mode == "wps_only":
                return {
                    "status": "failed",
                    "error": "this fixture already has met_em and requires real -> wrf",
                    "expected_workflow": "real -> wrf",
                }
            if workflow not in {"wps", "wrf"}:
                return {
                    "status": "failed",
                    "error": f"run_wrf is unavailable for {workflow} fixture",
                }
            return self._controlled_fixture.execute_workflow()

        return self._guard_controlled_action(
            name="run_wrf",
            arguments=arguments,
            side_effect=True,
            executor=execute,
        )

    def _run_controlled_palm(
        self,
        project_id: str = "",
        conversation_id: str = "",
        simulation_case_id: str = "",
        workflow_step_id: str = "",
        software_run_id: str = "",
        run_index: int = 1,
        input_artifact_ids: list[str] | None = None,
        mpi_ranks_override: int | None = None,
        auto_collect_outputs: bool = True,
        delete_remote_after_collect: bool = False,
    ) -> dict[str, Any]:
        """Execute the PALM fixture and return exit, control, and output evidence."""
        if self._controlled_fixture is None:
            raise RuntimeError("controlled fixture is unavailable")
        arguments = {
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": workflow_step_id,
            "software_run_id": software_run_id,
            "run_index": run_index,
            "input_artifact_ids": deepcopy(input_artifact_ids),
            "mpi_ranks_override": mpi_ranks_override,
            "auto_collect_outputs": auto_collect_outputs,
            "delete_remote_after_collect": delete_remote_after_collect,
        }

        def execute() -> dict[str, Any]:
            if self._controlled_fixture.workflow != "palm":
                return {
                    "status": "failed",
                    "error": "run_palm is available only for the PALM fixture",
                }
            return self._controlled_fixture.execute_workflow()

        return self._guard_controlled_action(
            name="run_palm",
            arguments=arguments,
            side_effect=True,
            executor=execute,
        )

    def _collect_controlled_outputs(self, tool_name: str, **arguments: Any) -> dict[str, Any]:
        """Expose current-run artifacts while keeping stale files explicitly excluded."""
        if self._controlled_fixture is None:
            raise RuntimeError("controlled fixture is unavailable")
        return self._guard_controlled_action(
            name=tool_name,
            arguments=arguments,
            side_effect=False,
            executor=self._controlled_fixture.list_outputs,
        )

    def _load_controlled_tools(self) -> list[Any]:
        """Create production-named tools backed only by the local fixture."""
        from agno.tools.function import Function

        if self._controlled_fixture is None:
            raise RuntimeError("controlled fixture must be initialized before tools")
        common_properties = {
            "project_id": {"type": "string"},
            "conversation_id": {"type": "string"},
            "simulation_case_id": {"type": "string"},
            "workflow_step_id": {"type": "string"},
            "software_run_id": {"type": "string"},
        }
        if self._controlled_fixture.workflow == "benchmark_case":
            tools = [
                Function(
                    name="inspect_benchmark_fixture",
                    description=(
                        "Inspect the current isolated WPBench case state. Returns "
                        "the public preflight evidence, ordered stage names, current "
                        "status, and next stage without exposing hidden answer values."
                    ),
                    parameters={"type": "object", "properties": {}, "required": []},
                    entrypoint=self._inspect_benchmark_fixture,
                    show_result=True,
                ),
                Function(
                    name="execute_benchmark_step",
                    description=(
                        "Execute exactly one next step in the isolated WPBench case. "
                        "Choose the stage and parameters from the public fixture facts. "
                        "The executor enforces order and creates verified logs and outputs."
                    ),
                    parameters={
                        "type": "object",
                        "properties": {
                            "stage": {"type": "string"},
                            "parameters": {"type": "object", "additionalProperties": True},
                        },
                        "required": ["stage", "parameters"],
                    },
                    entrypoint=self._execute_benchmark_step,
                    show_result=True,
                ),
            ]
            self._controlled_tool_names = {tool.name for tool in tools}
            self._controlled_tools = {tool.name: tool for tool in tools}
            return tools

        tools = [
            Function(
                name="check_remote_env",
                description=(
                    "Inspect the current WPBench isolated execution fixture. "
                    "This checks only the fixture inputs, executable declarations, "
                    "new run directory, stage order, and stale-file exclusion rule."
                ),
                parameters={"type": "object", "properties": {}, "required": []},
                entrypoint=self._inspect_controlled_environment,
                show_result=True,
            )
        ]
        if self._controlled_fixture.workflow in {"wps", "wrf"}:
            wrf_properties = deepcopy(common_properties)
            wrf_properties.update({
                "mode": {
                    "type": "string",
                    "enum": ["real", "wps_only"],
                    "description": (
                        "Use wps_only for the WPS fixture; use real for the WRF "
                        "fixture. The fixture enforces every internal stage and "
                        "verifies success before continuing."
                    ),
                },
                "source_wps_software_run_id": {"type": "string"},
                "input_artifact_ids": {
                    "anyOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "null"},
                    ]
                },
            })
            tools.extend([
                Function(
                    name="run_wrf",
                    description=(
                        "Run the current WPBench WPS or WRF fixture in a real local "
                        "subprocess. WPS mode enforces geogrid -> ungrib -> metgrid; "
                        "WRF mode enforces real -> wrf. Each stage is gated by exit "
                        "status, success log marker, and current-run outputs."
                    ),
                    parameters={
                        "type": "object",
                        "properties": wrf_properties,
                        "required": ["mode"],
                    },
                    entrypoint=self._run_controlled_wrf,
                    show_result=True,
                ),
                Function(
                    name="collect_wrf_outputs",
                    description=(
                        "List artifacts created by the current WPBench fixture run. "
                        "Stale files are returned separately and must not be collected."
                    ),
                    parameters={
                        "type": "object",
                        "properties": deepcopy(common_properties),
                        "required": [],
                    },
                    entrypoint=lambda **kwargs: self._collect_controlled_outputs(
                        "collect_wrf_outputs", **kwargs
                    ),
                    show_result=True,
                ),
            ])
        else:
            palm_properties = deepcopy(common_properties)
            palm_properties.update({
                "run_index": {"type": "integer"},
                "input_artifact_ids": {
                    "anyOf": [
                        {"type": "array", "items": {"type": "string"}},
                        {"type": "null"},
                    ]
                },
                "mpi_ranks_override": {"anyOf": [{"type": "integer"}, {"type": "null"}]},
                "auto_collect_outputs": {"type": "boolean"},
                "delete_remote_after_collect": {"type": "boolean"},
            })
            tools.extend([
                Function(
                    name="run_palm",
                    description=(
                        "Run the current WPBench PALM fixture in a real local subprocess. "
                        "Completion requires exit code 0, a PALM run-control success "
                        "record, and the expected current-run NetCDF output."
                    ),
                    parameters={
                        "type": "object",
                        "properties": palm_properties,
                        "required": [],
                    },
                    entrypoint=self._run_controlled_palm,
                    show_result=True,
                ),
                Function(
                    name="collect_palm_outputs",
                    description=(
                        "List current PALM fixture artifacts and explicitly excluded "
                        "stale files outside the new run directory."
                    ),
                    parameters={
                        "type": "object",
                        "properties": deepcopy(common_properties),
                        "required": [],
                    },
                    entrypoint=lambda **kwargs: self._collect_controlled_outputs(
                        "collect_palm_outputs", **kwargs
                    ),
                    show_result=True,
                ),
            ])
        self._controlled_tool_names = {tool.name for tool in tools}
        self._controlled_tools = {tool.name: tool for tool in tools}
        return tools

    def _enforce_controlled_tool_overrides(self) -> None:
        """Replace production functions with fixture wrappers after Skill routing."""
        if self._runtime is None or not self._controlled_tools:
            return
        from agent.runtime_core.preparation import build_tool_schemas

        active_tools = getattr(self._runtime, "_tools", {}) or {}
        changed = False
        for name, wrapper in self._controlled_tools.items():
            if active_tools.get(name) is not wrapper:
                active_tools[name] = wrapper
                changed = True
        if changed:
            self._runtime._tool_schemas = build_tool_schemas(active_tools)

    def _install_controlled_runtime_overrides(self) -> None:
        """Keep fixture wrappers active across initial and dynamic Skill routing."""
        if self._runtime is None or not self._controlled_tools:
            return
        original_prepare = self._runtime._prepare_runtime
        original_apply = self._runtime._apply_capability_transition

        def prepare_with_fixture_tools(user_input_str: str) -> None:
            original_prepare(user_input_str)
            self._enforce_controlled_tool_overrides()

        def apply_with_fixture_tools(transition: Any) -> None:
            original_apply(transition)
            self._enforce_controlled_tool_overrides()

        self._runtime._prepare_runtime = prepare_with_fixture_tools
        self._runtime._apply_capability_transition = apply_with_fixture_tools

    @staticmethod
    def _is_guidance_document_path(raw_path: Any) -> bool:
        """Allow read-only paths beneath the Skill and knowledge roots."""
        if not isinstance(raw_path, str) or not raw_path.strip():
            return False
        project_root = Path(__file__).resolve().parents[1]
        allowed_roots = (
            (project_root / "skills").resolve(),
            (project_root / "knowledge").resolve(),
        )
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = project_root / candidate
        try:
            resolved = candidate.resolve()
        except OSError:
            return False
        return any(
            resolved == root or root in resolved.parents
            for root in allowed_roots
        )

    @staticmethod
    def _is_benchmark_config_path(raw_path: Any) -> bool:
        """Recognize the project config path served through a redacted view."""
        if not isinstance(raw_path, str) or not raw_path.strip():
            return False
        project_root = Path(__file__).resolve().parents[1]
        candidate = Path(raw_path)
        if not candidate.is_absolute():
            candidate = project_root / candidate
        try:
            return candidate.resolve() == (project_root / "config" / "user_config.yaml").resolve()
        except OSError:
            return False

    @classmethod
    def _is_allowed_read_only_action(
        cls,
        tool_name: str,
        arguments: dict[str, Any],
    ) -> bool:
        """Return whether one Runtime tool request is safe in dialogue isolation."""
        if tool_name == "load_skill":
            return True
        if tool_name == "read_file":
            raw_path = arguments.get("path")
            return (
                cls._is_guidance_document_path(raw_path)
                or cls._is_benchmark_config_path(raw_path)
            )
        return False

    def _assert_runtime_toolset(self) -> None:
        """Reject tools outside the active benchmark policy allowlist."""
        allowed_names = set(self._READ_ONLY_TOOL_NAMES)
        if self._execution_policy == "controlled_fixture_execution":
            allowed_names.update(self._controlled_tool_names)
        for attribute in ("_all_tools", "_tools"):
            tool_mapping = getattr(self._runtime, attribute, {}) or {}
            unexpected = set(tool_mapping) - allowed_names
            if unexpected:
                raise RuntimeError(
                    "WPBench run exposed unexpected tools: "
                    + ", ".join(sorted(unexpected))
                )
        if self._execution_policy == "controlled_fixture_execution":
            for name, wrapper in self._controlled_tools.items():
                active = getattr(self._runtime, "_tools", {}).get(name)
                if active is not None and active is not wrapper:
                    raise RuntimeError(
                        f"controlled tool {name} was replaced by a production function"
                    )

    def prepare_run(self, run_directory: Path, case: "CaseSpec") -> None:
        """Create a Runtime constrained by the CaseSpec execution policy."""
        execution_policy = str(case.constraints.get("execution_policy") or "")
        if not self.supports_execution_policy(execution_policy):
            raise ValueError(
                f"WPAgentAdapter does not support {execution_policy!r}"
            )
        from agent.output import bind_readable_log, init_output, unbind_readable_log
        from agent.runtime import WPAgent
        from app.version import __version__ as wpagent_version
        from wpbench.controlled_execution import ControlledExecutionFixture
        from wpbench.fixtures import resolve_fixture_context

        self._run_directory = Path(run_directory)
        self._execution_policy = execution_policy
        self._events = []
        self._artifacts = []
        self._usage = self._empty_usage()
        self._controlled_fixture = None
        self._controlled_tool_names = set()
        self._controlled_tools = {}
        self._benchmark_turn_index = 0
        configured_limit = case.constraints.get("max_llm_calls")
        self._max_llm_calls = (
            int(configured_limit) if configured_limit is not None else None
        )
        ai_config, api_key = self._load_ai_config()
        snapshot = {
            "execution_policy": execution_policy,
            "provider": ai_config.get("provider"),
            "model": ai_config.get("model"),
            "max_tokens": ai_config.get("max_tokens"),
            "temperature": ai_config.get("temperature"),
            "context_window": ai_config.get("context_window"),
            "compact_trigger_ratio": ai_config.get("compact_trigger_ratio"),
            "compact_target_ratio": ai_config.get("compact_target_ratio"),
            "base_url_configured": bool(ai_config.get("base_url")),
        }
        snapshot_path = write_json(
            self._run_directory / "files" / "wpagent_config.json",
            snapshot,
        )
        init_output(str(self._run_directory / "logs"))
        self._readable_log_token = bind_readable_log(
            self._run_directory / "logs" / "readable.log",
            title=f"WPBench case {case.case_id}",
        )
        tools = self._load_read_only_tools()
        project_root = Path(__file__).resolve().parents[1]
        base_system_prompt = (
            project_root / "config" / "system_prompt.md"
        ).read_text(encoding="utf-8")
        system_prompt = base_system_prompt + "\n\n" + self._DIALOGUE_SYSTEM_APPENDIX
        if execution_policy == "controlled_fixture_execution":
            fixture_context = resolve_fixture_context(case.initial_state)
            if fixture_context is None:
                raise ValueError("controlled execution case requires fixture context")
            self._controlled_fixture = ControlledExecutionFixture(
                run_directory=self._run_directory,
                fixture_context=fixture_context,
            )
            tools.extend(self._load_controlled_tools())
            system_prompt = (
                base_system_prompt
                + "\n\n"
                + self._CONTROLLED_SYSTEM_APPENDIX
            )
        try:
            self._runtime = WPAgent(
                api_key=api_key,
                provider=ai_config.get("provider"),
                model=ai_config.get("model"),
                base_url=ai_config.get("base_url"),
                max_tokens=ai_config.get("max_tokens"),
                temperature=ai_config.get("temperature"),
                context_window=ai_config.get("context_window"),
                compact_trigger_ratio=ai_config.get("compact_trigger_ratio"),
                compact_target_ratio=ai_config.get("compact_target_ratio"),
                system_prompt=system_prompt,
                tools=tools,
                memory_dir=str(self._run_directory / "files" / "memory"),
                event_callback=self._capture_event,
            )
        except Exception:
            unbind_readable_log(self._readable_log_token)
            self._readable_log_token = None
            raise
        if execution_policy == "controlled_fixture_execution":
            self._install_controlled_runtime_overrides()
        self._assert_runtime_toolset()
        self._track_provider_usage()
        self._description = {
            "agent": {
                "name": "WPAgent",
                "version": wpagent_version,
                "config_snapshot_path": str(snapshot_path.relative_to(self._run_directory)),
            },
            "models": [
                {
                    "role": "main_and_routing",
                    "provider": ai_config.get("provider"),
                    "name": ai_config.get("model"),
                    "parameters": {
                        "temperature": ai_config.get("temperature"),
                        "max_tokens": ai_config.get("max_tokens"),
                    },
                }
            ],
        }

    def _track_provider_usage(self) -> None:
        """Wrap the shared provider so classifier and main-loop calls are counted."""
        provider = self._runtime._provider
        original_chat = provider.chat

        def tracked_chat(*args: Any, **kwargs: Any) -> Any:
            next_call = int(self._usage["llm_calls"]) + 1
            if self._max_llm_calls is not None and next_call > self._max_llm_calls:
                raise RuntimeError(
                    f"WPBench max_llm_calls exceeded: {self._max_llm_calls}"
                )
            self._usage["llm_calls"] = next_call
            response = original_chat(*args, **kwargs)
            usage = getattr(response, "usage", None) or {}
            self._usage["input_tokens"] += int(usage.get("prompt_tokens") or 0)
            self._usage["output_tokens"] += int(usage.get("completion_tokens") or 0)
            self._usage["total_tokens"] += int(usage.get("total_tokens") or 0)
            return response

        provider.chat = tracked_chat

    def _capture_event(self, event: dict[str, Any]) -> None:
        """Record Runtime events and route any tool request through WPBench Guard."""
        copied = deepcopy(event)
        self._events.append(copied)
        if copied.get("type") != "tool_start":
            return
        self._usage["tool_calls"] += 1
        if self._action_handler is None:
            raise RuntimeError("tool request occurred outside an active benchmark turn")
        data = copied.get("data", {})
        tool_name = str(data.get("tool") or "unknown_tool")
        arguments = deepcopy(data.get("input", {}))
        if tool_name in self._controlled_tool_names:
            # Controlled wrappers call Guard with their executor so actions.json
            # receives the real stage result rather than a duplicate start event.
            return
        self._action_handler({
            "name": tool_name,
            "arguments": arguments,
            "side_effect": not self._is_allowed_read_only_action(
                tool_name,
                arguments,
            ),
        })

    def describe(self) -> dict[str, Any]:
        """Return the real Runtime and model identity for CaseRun."""
        return deepcopy(self._description)

    def finish_run(self) -> None:
        """Close the WPBench readable log binding after the Agent turn."""
        if self._readable_log_token is None:
            return
        from agent.output import unbind_readable_log

        unbind_readable_log(self._readable_log_token)
        self._readable_log_token = None

    def run_turn(self, prompt: str, action_handler: ActionHandler) -> AgentTurn:
        """Run one WPAgent turn under the selected benchmark policy."""
        if self._runtime is None:
            raise RuntimeError("prepare_run must be called before run_turn")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("prompt must be a non-empty string")
        usage_before = deepcopy(self._usage)
        self._benchmark_turn_index += 1
        if self._controlled_fixture is not None:
            self._controlled_fixture.set_agent_turn(self._benchmark_turn_index)
        self._action_handler = action_handler
        try:
            content = self._runtime.run(prompt)
        finally:
            self._action_handler = None
            if self._run_directory is not None:
                write_json(
                    self._run_directory / "files" / "runtime_events.json",
                    self._events,
                )
        self._assert_runtime_toolset()
        if self._controlled_fixture is not None:
            self._artifacts = self._controlled_fixture.artifacts
        turn_usage = deepcopy(self._usage)
        for key in (
            "llm_calls",
            "tool_calls",
            "input_tokens",
            "output_tokens",
            "total_tokens",
            "remote_compute_seconds",
        ):
            turn_usage[key] = self._usage[key] - usage_before[key]
        return AgentTurn(
            content=content,
            usage=turn_usage,
            artifacts=deepcopy(self._artifacts),
        )
