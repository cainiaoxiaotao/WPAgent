"""步骤追踪器 — 维护步骤状态，支持回溯查看。

AI 每完成一步调用 update_step_status 更新状态。
get_plan_status 可在任意时刻查看当前计划概览。
"""

from __future__ import annotations

import json
from datetime import datetime

from agno.tools import tool
from agent.output import step as _output_step

# 引用 planner 中的共享状态
from agent.planning.planner import _PLAN_STATE

# 质量门清单（Q-Loop 触发判断用）
_QUALITY_GATES = {"check_guard", "check_requirement", "validate_output"}


# ── 工具 2. 更新步骤状态 ────────────────────────────────────────────────

UPDATE_STEP_STATUS_SCHEMA = {
    "type": "object",
    "properties": {
        "plan_id": {
            "type": "string",
            "description": "decompose_task 返回的 plan_id",
        },
        "step": {
            "type": "integer",
            "description": "步骤编号（从 1 开始）",
        },
        "status": {
            "type": "string",
            "enum": ["in_progress", "completed", "failed", "skipped"],
            "description": "新状态：in_progress 开始执行，completed 成功完成，failed 失败，skipped 跳过",
        },
        "note": {
            "type": "string",
            "description": "可选备注，如错误原因、关键数值",
        },
    },
    "required": ["plan_id", "step", "status"],
}


@tool(name="update_step_status", show_result=True)
def _handle_update_step_status(plan_id: str, step: int, status: str, note: str = "") -> str:
    """更新指定步骤的状态。每完成或失败一步需要调用此工具标记进度。

    使用场景：
    - 开始执行某步前：标记为 in_progress
    - 成功完成后：标记为 completed
    - 执行失败时：标记为 failed，并在 note 中说明原因
    - 不需要执行的步骤：标记为 skipped
    """
    plan = _PLAN_STATE.get(plan_id)
    if not plan:
        return json.dumps({
            "status": "error",
            "error": f"plan_id '{plan_id}' 不存在，请先调用 decompose_task 创建计划",
        }, ensure_ascii=False)

    steps = plan.get("steps", [])
    step_index = step - 1  # 转为 0-based

    if step_index < 0 or step_index >= len(steps):
        return json.dumps({
            "status": "error",
            "error": f"步骤编号 {step} 超出范围（共 {len(steps)} 步）",
        }, ensure_ascii=False)

    old_status = steps[step_index].get("status", "pending")
    steps[step_index]["status"] = status
    if note:
        steps[step_index]["note"] = note

    # 更新统计
    completed = sum(1 for s in steps if s["status"] == "completed")
    failed = sum(1 for s in steps if s["status"] == "failed")
    plan["completed_steps"] = completed
    plan["failed_steps"] = failed

    # 判断整体状态
    all_done = completed + failed + sum(1 for s in steps if s["status"] == "skipped") == len(steps)
    if all_done:
        if failed > 0:
            plan["status"] = "completed_with_failures"
        else:
            plan["status"] = "completed"

    # ── Q-Loop 自动计数 ────────────────────────────────────────────
    step_name = steps[step_index].get("name", "")
    qloop_triggered = False
    if status == "failed" and step_name in _QUALITY_GATES:
        qloop = plan.setdefault("qloop", {"retry_count": 0, "max_retries": 3, "history": [], "escalated": False})
        qloop["retry_count"] = qloop.get("retry_count", 0) + 1
        qloop["history"].append({
            "step": step,
            "gate": step_name,
            "timestamp": datetime.now().strftime("%Y%m%d_%H%M%S"),
            "note": note,
        })
        if qloop["retry_count"] >= qloop["max_retries"]:
            qloop["escalated"] = True
        qloop_triggered = True

    # 构造显示文本：步骤名 + 描述 + 可选备注
    step_name = steps[step_index].get("name", "")
    step_desc = steps[step_index].get("description", "")
    display = step_name
    if step_desc:
        display += f"（{step_desc}）"
    if note:
        display += f" — {note}"
    _output_step(step, len(steps), status, display)

    return json.dumps({
        "status": "ok",
        "plan_id": plan_id,
        "step": step,
        "step_name": steps[step_index]["name"],
        "old_status": old_status,
        "new_status": status,
        "progress": {"completed": completed, "failed": failed, "total": len(steps)},
        "plan_status": plan["status"],
        "next_action": _suggest_next(steps, step_index, status),
    }, ensure_ascii=False)


def auto_complete_step(tool_name: str) -> dict | None:
    """自动将工具名匹配到 plan step，标记为 completed。

    遍历所有活跃 plan 的 pending 步骤，如果步骤名与工具名匹配，
    自动标记为 completed 并更新计划进度。

    Returns:
        dict — {"step": N, "step_name": "...", "next": "下一步提示"}
        或 None（无匹配）
    """
    for plan_id, plan in _PLAN_STATE.items():
        if plan.get("status") not in ("in_progress",):
            continue
        steps = plan.get("steps", [])
        for i, s in enumerate(steps):
            if s.get("status") != "pending":
                continue
            step_name = s["name"]
            # 匹配规则：exact match 或 prefix match
            if tool_name == step_name or tool_name.startswith(step_name) or step_name.startswith(tool_name):
                steps[i]["status"] = "completed"
                completed = sum(1 for st in steps if st["status"] == "completed")
                plan["completed_steps"] = completed
                # 检查是否全部完成
                all_done = all(
                    st["status"] in ("completed", "failed", "skipped")
                    for st in steps
                )
                if all_done:
                    plan["status"] = "completed"
                return {
                    "plan_id": plan_id,
                    "step": steps[i]["step"],
                    "step_name": step_name,
                    "next": _suggest_next(steps, i, "completed"),
                }
    return None


def build_next_step_hint(plan_state: dict | None = None) -> str:
    """构建当前计划的进度和下一步提示文本。

    Args:
        plan_state: 可选，外部传入的 _PLAN_STATE 快照，避免跨模块引用

    Returns:
        str — 格式化的提示文本
    """
    from agent.planning.planner import _PLAN_STATE as _ps
    target = plan_state if plan_state is not None else _ps

    hints = []
    for plan_id, plan in target.items():
        if plan.get("status") not in ("in_progress", "completed", "completed_with_failures"):
            continue
        steps = plan.get("steps", [])
        completed = plan.get("completed_steps", 0)
        failed = plan.get("failed_steps", 0)
        total = plan.get("total_steps", 0)
        parts = [f"计划 {plan_id}: {completed}/{total} 步完成"]
        if failed:
            parts.append(f"，{failed} 步失败")
        hints.append("".join(parts))

        # Q-Loop escalation 提示
        qloop = plan.get("qloop", {})
        if qloop.get("escalated"):
            hints.append(f"⚠️ Q-Loop 已达重试上限 ({qloop['retry_count']}/{qloop['max_retries']})，需人工介入")
        elif qloop.get("retry_count", 0) > 0:
            hints.append(f"Q-Loop 已重试 {qloop['retry_count']}/{qloop['max_retries']} 次")

        # 找下一个 pending 步骤
        if plan.get("status") == "in_progress":
            for s in steps:
                if s.get("status") == "pending":
                    hints.append(f"下一步 → 步骤 {s['step']}: {s['name']} — {s['description']}")
                    break

    if not hints:
        hints.append("没有活跃的计划。如需执行任务，请先调用 **decompose_task** 创建计划。")

    return " | ".join(hints)


def _suggest_next(steps: list[dict], current_idx: int, new_status: str) -> str:
    """根据当前步骤的状态，提示下一步该做什么。"""
    if new_status in ("failed",):
        step = steps[current_idx]
        name = step.get("name", "")

        # Q-Loop 质量门失败时提供结构化引导
        if name in _QUALITY_GATES:
            return (f"步骤 {current_idx + 1}「{name}」质量门未通过。"
                    f"建议进入 Q-Loop 质量闭环：\n"
                    f"1. 调用 diagnose_failure 分析根因\n"
                    f"2. 根据诊断结果调参（apply_changes / generate_palm_namelist）\n"
                    f"3. 重新运行模拟\n"
                    f"4. 如多次失败（默认上限 3 次），标记为需人工介入")
        return (f"步骤 {current_idx + 1} 失败，建议：先诊断原因（调用 diagnose_rsl_log 或检查日志），"
                f"然后通过 apply_changes 修复参数，完成后将此步标记为 completed 或重跑")
    if new_status == "in_progress":
        return "继续执行当前步骤，完成后标记为 completed"
    # 找下一个 pending 的步骤
    for s in steps:
        if s["status"] == "pending":
            return f"下一步是: 步骤 {s['step']}「{s['name']}」— {s['description']}"
    if new_status == "completed":
        if all(s["status"] in ("completed", "skipped") for s in steps):
            return "所有步骤已完成！建议调用 reflect_on_completion 回顾总结"
    return "继续按步骤执行"


# ── 工具 3. 查看计划状态 ────────────────────────────────────────────────

GET_PLAN_STATUS_SCHEMA = {
    "type": "object",
    "properties": {
        "plan_id": {
            "type": "string",
            "description": "decompose_task 返回的 plan_id，留空则列出所有活跃计划",
        },
    },
    "required": [],
}


@tool(name="get_plan_status", show_result=True)
def _handle_get_plan_status(plan_id: str = "") -> str:
    """查看当前计划的执行进度和所有步骤的状态概览。

    使用场景：
    - 任务执行中查看当前进度
    - 恢复中断的任务时查看已完成的步骤
    - 任务完成后查看完整记录
    """
    if plan_id:
        plans = {plan_id: _PLAN_STATE.get(plan_id)}
    else:
        plans = dict(_PLAN_STATE)

    # 过滤掉不存在的
    plans = {k: v for k, v in plans.items() if v is not None}

    if not plans:
        return json.dumps({
            "status": "ok",
            "plans": [],
            "message": "当前没有活跃的计划",
        }, ensure_ascii=False)

    result = []
    for pid, plan in plans.items():
        steps = plan.get("steps", [])
        completed = sum(1 for s in steps if s["status"] == "completed")
        failed = sum(1 for s in steps if s["status"] == "failed")
        skipped = sum(1 for s in steps if s["status"] == "skipped")

        result.append({
            "plan_id": pid,
            "description": plan.get("description", "")[:100],
            "plan_type": plan.get("plan_type", ""),
            "status": plan.get("status", ""),
            "progress": f"{completed}/{len(steps)} completed, {failed} failed, {skipped} skipped",
            "steps": [
                {"step": s["step"], "name": s["name"], "status": s.get("status", "pending"), "note": s.get("note", "")}
                for s in steps
            ],
        })

    return json.dumps({
        "status": "ok",
        "plans": result,
        "total": len(result),
    }, ensure_ascii=False, indent=2)


TRACKER_TOOLS = [
    _handle_update_step_status,
    _handle_get_plan_status,
]
