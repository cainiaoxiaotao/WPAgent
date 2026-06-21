"""反思引擎 — 执行完成后回顾总结，驱动经验积累。

reflect_on_completion 分析已完成计划中的成功/失败步骤，
为 AI 提供经验总结，供后续调用 write_experience 写入知识库。
"""

from __future__ import annotations

import json
from datetime import datetime

from agno.tools import tool
from agent.output import log_tool, plan as _output_plan, info as _output_info

# 引用 planner 中的共享状态
from agent.planning.planner import _PLAN_STATE


# ── 工具 4. 完成反思 ────────────────────────────────────────────────────

REFLECT_SCHEMA = {
    "type": "object",
    "properties": {
        "plan_id": {
            "type": "string",
            "description": "decompose_task 返回的 plan_id",
        },
    },
    "required": ["plan_id"],
}


@tool(name="reflect_on_completion", show_result=True)
@log_tool("回顾计划")
def _handle_reflect_on_completion(plan_id: str) -> str:
    """回顾已完成或失败的计划，总结经验和教训。

    在所有步骤执行完毕后调用此工具进行回顾分析。
    分析结果包括：步骤概览、成功/失败原因、可复用的经验。
    阅读分析结果后，如果有值得记录的经验，请调用 write_experience 保存到知识库。
    """

    plan = _PLAN_STATE.get(plan_id)
    if not plan:
        return json.dumps({
            "status": "error",
            "error": f"plan_id '{plan_id}' 不存在",
        }, ensure_ascii=False)

    steps = plan.get("steps", [])
    total = len(steps)
    completed = sum(1 for s in steps if s["status"] == "completed")
    failed = sum(1 for s in steps if s["status"] == "failed")
    skipped = sum(1 for s in steps if s["status"] == "skipped")

    # 识别失败步骤
    failed_steps = [s for s in steps if s["status"] == "failed"]
    # 识别有备注的步骤（关键信息）
    noted_steps = [s for s in steps if s.get("note")]

    # 生成经验建议
    experience_suggestions = []
    if failed_steps:
        for fs in failed_steps:
            note = fs.get("note", "未记录原因")
            experience_suggestions.append(
                f"步骤 {fs['step']}「{fs['name']}」失败: {note}"
            )

    if completed + skipped == total:
        overall = "全部完成"
    elif failed > 0 and completed + skipped + failed == total:
        overall = f"部分失败: {completed} 完成, {failed} 失败, {skipped} 跳过"
    else:
        overall = f"未完成: {completed}/{total} 完成"

    # 生成包含经验建议的反思报告
    reflection = {
        "status": "ok",
        "plan_id": plan_id,
        "description": plan.get("description", "")[:200],
        "plan_type": plan.get("plan_type", ""),
        "overall": overall,
        "stats": {
            "total": total,
            "completed": completed,
            "failed": failed,
            "skipped": skipped,
        },
        "failed_steps": [
            {"step": s["step"], "name": s["name"], "note": s.get("note", "")}
            for s in failed_steps
        ],
        "key_observations": [
            {"step": s["step"], "name": s["name"], "note": s.get("note", "")}
            for s in noted_steps
        ],
        "experience_suggestions": experience_suggestions if experience_suggestions else None,
        "advice": (
            "请根据以上反思结果，如果有值得记录的经验教训，"
            "调用 write_experience 工具保存到 knowledge/experience/ 目录"
            if experience_suggestions else
            "本次执行顺利，没有需要特别记录的经验。"
        ),
    }

    _output_info(f"反思: {overall}")
    return json.dumps(reflection, ensure_ascii=False, indent=2)


REFLECTOR_TOOLS = [
    _handle_reflect_on_completion,
]
