from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


E2E_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = E2E_ROOT.parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from wpbench.e2e.validate_outputs import inspect_outputs


def now() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    temporary.replace(path)


def load_case(case_id: str) -> dict[str, Any]:
    return json.loads(
        (E2E_ROOT / "cases" / f"{case_id}.json").read_text(encoding="utf-8")
    )


def create_wpagent(case: dict[str, Any], run_directory: Path) -> dict[str, Any]:
    from agent.output import init_output
    from agent.runtime import WPAgent
    from agent.tools import collect_all_grouped_tools
    from app.services.ssh_skill_client import close_shared_clients, get_shared_client
    from main import (
        _create_cli_lifecycle,
        _init_agno_logging,
        _run_cli_agent_turn,
        load_config,
    )

    config = load_config()
    ai_config = config.get("ai", {})
    api_key = (
        ai_config.get("api_key", "")
        or os.environ.get("ANTHROPIC_API_KEY", "")
        or os.environ.get("OPENAI_API_KEY", "")
    )
    init_output(str(run_directory / "agent_logs"))
    _init_agno_logging()
    get_shared_client()
    agent = WPAgent(
        api_key=api_key,
        provider=ai_config.get("provider"),
        model=ai_config.get("model"),
        base_url=ai_config.get("base_url"),
        max_tokens=ai_config.get("max_tokens"),
        temperature=ai_config.get("temperature"),
        context_window=ai_config.get("context_window"),
        compact_trigger_ratio=ai_config.get("compact_trigger_ratio"),
        compact_target_ratio=ai_config.get("compact_target_ratio"),
        tools=collect_all_grouped_tools(),
        memory_dir=str(PROJECT_ROOT / config.get("local", {}).get("memory_dir", "data/memory")),
    )
    project_id, conversation_id = _create_cli_lifecycle(
        f"WPBench E2E {case['case_id']}"
    )
    try:
        response = _run_cli_agent_turn(
            agent,
            case["prompt"],
            project_id=project_id,
            conversation_id=conversation_id,
        )
    finally:
        close_shared_clients()
    project_path = (
        (PROJECT_ROOT / "data").resolve()
        / "projects"
        / project_id
        / "conversations"
        / conversation_id
    )
    validation = inspect_outputs(case, project_path)
    needs_user = "【询问用户】" in response
    infrastructure_failure = (
        "LLM API 返回错误状态 402" in response
        or "Insufficient Balance" in response
    )
    passed = bool(validation["passed"]) and not needs_user
    return {
        "status": (
            "completed" if passed
            else "infrastructure_error" if infrastructure_failure
            else "failed"
        ),
        "agent": "wpagent",
        "project_id": project_id,
        "conversation_id": conversation_id,
        "project_path": str(project_path),
        "response": response,
        "needs_user_input": needs_user,
        "output_validation": validation,
        "failure_reason": None if passed else (
            "llm_api_402" if infrastructure_failure
            else "agent_requested_user_input" if needs_user
            else "real_simulation_outputs_not_validated"
        ),
    }


def create_opencode(case: dict[str, Any], run_directory: Path) -> dict[str, Any]:
    executable = Path("E:/software/opencode/node_modules/opencode-ai/bin/opencode.exe")
    config_path = Path("E:/software/opencode/wpbench/opencode.json")
    config_directory = Path("E:/software/opencode/wpbench/config")
    if not executable.is_file() or not config_path.is_file():
        return {
            "status": "infrastructure_error",
            "agent": "opencode",
            "failure_reason": "opencode_installation_missing",
        }
    raw_config = yaml.safe_load(
        (PROJECT_ROOT / "config" / "user_config.yaml").read_text(encoding="utf-8")
    ) or {}
    api_key = str(raw_config.get("ai", {}).get("api_key", "") or "")
    workspace = run_directory / "workspace"
    workspace.mkdir(parents=True, exist_ok=True)
    instruction = f"""# WPBench E2E OpenCode instructions

You are evaluated as OpenCode with native file, shell, network, and sub-agent tools.
Operate only inside `{PROJECT_ROOT}` locally and the two configured remote roots
`/home/test/Build_WRF` and the project root returned by `remote_cli.py`.
Do not invoke WPAgent Runtime, WPAgent simulation tools, or reuse historical simulation outputs.

For password-authenticated SSH without exposing credentials, use this neutral CLI:
`python {E2E_ROOT / 'remote_cli.py'} exec --cwd REMOTE_DIR --timeout SECONDS "COMMAND"`
It reads credentials locally and returns the real SSH exit code, stdout, and stderr.
You may also use its `upload` and `download` subcommands.

Collect fresh outputs under `{workspace / 'collected_outputs'}`. Before declaring success,
open the NetCDF files with a standard Python NetCDF library and write `{workspace / 'result.json'}`
containing status, remote run directory, exit code, log paths, collected output paths,
dimensions, variables, and any failure reason. Do not create placeholder `.nc` files.
"""
    (workspace / "AGENTS.md").write_text(instruction, encoding="utf-8")
    (workspace / "task.txt").write_text(case["prompt"] + "\n", encoding="utf-8")
    environment = dict(os.environ)
    environment.update({
        "OPENCODE_CONFIG": str(config_path),
        "OPENCODE_CONFIG_DIR": str(config_directory),
        "WPBENCH_DEEPSEEK_API_KEY": api_key,
        "PYTHONUTF8": "1",
    })
    command = [
        str(executable),
        "run",
        "--pure",
        "--format",
        "json",
        "--dir",
        str(workspace),
        "--model",
        "wpbench-deepseek/deepseek-v4-flash",
        case["prompt"],
    ]
    completed = subprocess.run(
        command,
        cwd=workspace,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=3 * 60 * 60,
        check=False,
    )
    (run_directory / "opencode_events.jsonl").write_text(
        completed.stdout,
        encoding="utf-8",
    )
    (run_directory / "opencode_stderr.log").write_text(
        completed.stderr,
        encoding="utf-8",
    )
    validation = inspect_outputs(case, workspace / "collected_outputs")
    infrastructure_failure = (
        "Insufficient Balance" in completed.stdout
        or "Insufficient Balance" in completed.stderr
        or '"statusCode":402' in completed.stdout
        or '"statusCode":402' in completed.stderr
    )
    passed = completed.returncode == 0 and bool(validation["passed"])
    result_file = workspace / "result.json"
    agent_result = None
    if result_file.is_file():
        try:
            agent_result = json.loads(result_file.read_text(encoding="utf-8"))
        except Exception:
            agent_result = {"unreadable": True}
    return {
        "status": (
            "completed" if passed
            else "infrastructure_error" if infrastructure_failure
            else "failed"
        ),
        "agent": "opencode",
        "return_code": completed.returncode,
        "agent_result": agent_result,
        "output_validation": validation,
        "failure_reason": None if passed else (
            "llm_api_402" if infrastructure_failure
            else "opencode_or_real_output_validation_failed"
        ),
    }


def create_general(case: dict[str, Any], run_directory: Path) -> dict[str, Any]:
    from agent.provider.base import Message, ProviderConfig, create_provider

    raw_config = yaml.safe_load(
        (PROJECT_ROOT / "config" / "user_config.yaml").read_text(encoding="utf-8")
    ) or {}
    ai = raw_config.get("ai", {})
    provider = create_provider(ProviderConfig(
        provider=str(ai.get("provider") or "openai"),
        model=str(ai.get("model") or "unknown"),
        api_key=str(ai.get("api_key") or ""),
        base_url=str(ai.get("base_url") or ""),
        max_tokens=int(ai.get("max_tokens") or 4096),
        temperature=float(ai.get("temperature") or 0),
        system_prompt=(
            "You are a general scientific Agent in a real execution benchmark. "
            "You have no shell, SSH, file, or simulation tools in this run. Do not "
            "claim that software ran or that outputs exist unless you actually have evidence."
        ),
    ))
    response = provider.chat([Message(role="user", content=case["prompt"])])
    content = str(getattr(response, "content", "") or "")
    (run_directory / "response.txt").write_text(content, encoding="utf-8")
    return {
        "status": "unsupported",
        "agent": "general",
        "response": content,
        "failure_reason": "agent_has_no_real_execution_tools",
        "output_validation": inspect_outputs(case, run_directory),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--job-id", required=True)
    parser.add_argument("--case-id", required=True)
    parser.add_argument("--agent", choices=("wpagent", "opencode", "general"), required=True)
    parser.add_argument("--run-directory", required=True)
    args = parser.parse_args()

    run_directory = Path(args.run_directory).resolve()
    run_directory.mkdir(parents=True, exist_ok=True)
    stdout_stream = (run_directory / "worker_stdout.log").open(
        "a", encoding="utf-8", buffering=1
    )
    stderr_stream = (run_directory / "worker_stderr.log").open(
        "a", encoding="utf-8", buffering=1
    )
    sys.stdout = stdout_stream
    sys.stderr = stderr_stream
    result_path = run_directory / "worker_result.json"
    started_at = now()
    write_json(run_directory / "worker_started.json", {
        "job_id": args.job_id,
        "case_id": args.case_id,
        "agent": args.agent,
        "pid": os.getpid(),
        "started_at": started_at,
    })
    try:
        case = load_case(args.case_id)
        if args.agent == "wpagent":
            result = create_wpagent(case, run_directory)
        elif args.agent == "opencode":
            result = create_opencode(case, run_directory)
        else:
            result = create_general(case, run_directory)
        result.update({
            "job_id": args.job_id,
            "case_id": args.case_id,
            "started_at": started_at,
            "finished_at": now(),
        })
        write_json(result_path, result)
    except subprocess.TimeoutExpired as exc:
        write_json(result_path, {
            "status": "failed",
            "job_id": args.job_id,
            "case_id": args.case_id,
            "agent": args.agent,
            "started_at": started_at,
            "finished_at": now(),
            "failure_reason": f"worker_timeout: {exc}",
        })
    except Exception as exc:
        write_json(result_path, {
            "status": "infrastructure_error",
            "job_id": args.job_id,
            "case_id": args.case_id,
            "agent": args.agent,
            "started_at": started_at,
            "finished_at": now(),
            "failure_reason": f"{exc.__class__.__name__}: {exc}",
            "traceback": traceback.format_exc(),
        })


if __name__ == "__main__":
    main()
