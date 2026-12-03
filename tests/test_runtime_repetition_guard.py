"""Runtime duplicate context-loading protection tests."""

from __future__ import annotations

import json

from agent.runtime_core.capability_loading import (
    ActiveCapabilityState,
    build_capability_transition,
)
from agent.runtime_core.repetition_guard import RuntimeRepetitionGuard
from agent.tools import collect_all_grouped_tools


def _all_tools_by_name():
    """Return the real tool repository indexed by function name."""
    return {tool.name: tool for tool in collect_all_grouped_tools()}


# 验证成功读取过的同一文件片段会返回紧凑缓存提示。
def test_identical_successful_file_read_is_not_repeated():
    guard = RuntimeRepetitionGuard()
    tool_input = {"path": "skills/demo/SKILL.md", "max_lines": 80, "offset": 0}

    assert guard.duplicate_read_result("read_file", tool_input) is None
    guard.remember_read_result("read_file", tool_input, "file content")
    duplicate = json.loads(
        guard.duplicate_read_result("read_file", tool_input) or "{}"
    )

    assert duplicate["status"] == "ok"
    assert duplicate["cached"] is True


# 验证分页参数不同仍允许读取，失败结果也不会进入成功缓存。
def test_different_or_failed_file_read_remains_available():
    guard = RuntimeRepetitionGuard()
    first = {"path": "logs/run.log", "max_lines": 50, "offset": 0}
    second = {"path": "logs/run.log", "max_lines": 50, "offset": 50}
    failed = {"path": "missing.txt"}

    guard.remember_read_result("read_file", first, "first page")
    guard.remember_read_result(
        "read_file",
        failed,
        json.dumps({"status": "failed", "error": "missing"}),
    )

    assert guard.duplicate_read_result("read_file", second) is None
    assert guard.duplicate_read_result("read_file", failed) is None


# 验证重复加载 Skill 时仍完成工具切换，但不再重复返回正文。
def test_repeated_skill_payload_omits_already_delivered_body():
    all_tools = _all_tools_by_name()
    transition = build_capability_transition(
        skill_names_json='["wrf-execution"]',
        mode="stage",
        reason="continue WRF",
        current_state=ActiveCapabilityState(
            stage_skill_names=["lifecycle-management", "wrf-execution"],
        ),
        current_tools={"load_skill": all_tools["load_skill"]},
        all_tools=all_tools,
    )

    payload = transition.result_payload(
        {"lifecycle-management", "wrf-execution"}
    )

    assert "run_wrf" in transition.active_tools
    assert all(item["content"] == "" for item in payload["loaded_skills"])
    assert all(
        item["delivery_status"] == "already_available"
        for item in payload["loaded_skills"]
    )


# 验证连续两轮只重复请求上下文时会进入强制收束。
def test_repeated_context_only_rounds_force_final_response():
    guard = RuntimeRepetitionGuard()

    guard.begin_tool_round(2)
    guard.observe_tool_call(duplicate_context=True)
    guard.observe_tool_call(duplicate_context=True)
    assert guard.finish_tool_round() == "warn"

    guard.begin_tool_round(1)
    guard.observe_tool_call(duplicate_context=True)
    assert guard.finish_tool_round() == "force_final"


# 验证任何产生新信息的工具调用都会重置连续无进展计数。
def test_progress_resets_context_only_round_counter():
    guard = RuntimeRepetitionGuard(consecutive_context_only_rounds=1)

    guard.begin_tool_round(2)
    guard.observe_tool_call(duplicate_context=True)
    guard.observe_tool_call(duplicate_context=False)

    assert guard.finish_tool_round() == "none"
    assert guard.consecutive_context_only_rounds == 0
