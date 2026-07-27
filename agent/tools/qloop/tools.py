"""Q-Loop 质量闭环 — 统一诊断入口 + 重试状态查询。

diagnose_failure:
  接收质量门（guard/requirement/validation）的返回结果，执行三层诊断：
  Layer 1 — 规则直接读取已有 auto_fixes/suggested_fixes
  Layer 2 — 知识库搜索匹配历史经验
  Layer 3 — 标记 needs_llm，让 LLM 推理

get_qloop_status:
  查询当前 WorkflowStep 的失败状态、诊断建议和修复进度。
"""

from __future__ import annotations

from agent.output import info
import json
from datetime import datetime
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool

_V4_ROOT = Path(__file__).resolve().parents[3]

# ── 质量门名称清单（用于 tracker.py 判断） ──────────────────────────────

QUALITY_GATES = {"check_guard", "check_requirement", "validate_output"}


# ── 工具 1: diagnose_failure ──────────────────────────────────────────────

DIAGNOSE_FAILURE_SCHEMA = {
    "type": "object",
    "properties": {
        "gate_result": {
            "type": "string",
            "description": "质量门返回的完整 JSON 字符串（check_guard / check_requirement / validate_output 的输出）",
        },
        "gate_type": {
            "type": "string",
            "enum": ["guard", "requirement", "validation"],
            "description": "质量门类型",
        },
        "stage": {
            "type": "string",
            "enum": ["wrf", "palm"],
            "description": "模拟类型",
        },
        "trial_dir": {
            "type": "string",
            "description": "trial 目录路径（可选，用于知识库搜索的上下文）",
        },
    },
    "required": ["gate_result", "gate_type", "stage"],
}


@tool(name="diagnose_failure", show_result=True)
@log_tool("Q-Loop 诊断")
def _handle_diagnose_failure(
    gate_result: str,
    gate_type: str,
    stage: str,
    trial_dir: str = "",
) -> str:
    """质量门不通过后的统一诊断入口。

    三层诊断策略：
    Layer 1 — 规则引擎：直接读取已有自动修复建议（auto_fixes / suggested_fixes）
    Layer 2 — 知识库：搜索匹配的历史经验
    Layer 3 — LLM：前两层无匹配时标记 needs_llm，LLM 自行推理

    返回统一格式的修复方案列表。
    """
    # info("[tool calling]: diagnose_failure")
    import traceback

    try:
        parsed = json.loads(gate_result)
    except json.JSONDecodeError as e:
        return json.dumps({
            "status": "error",
            "error": f"gate_result 不是有效 JSON: {e}",
        }, ensure_ascii=False)

    fixes: list[dict] = []
    layer = 1
    needs_human = False

    # ── Layer 1: 规则读取 ──────────────────────────────────────────
    if gate_type == "guard":
        layer, fixes = _layer1_guard(parsed)
    elif gate_type == "requirement":
        layer, fixes = _layer1_requirement(parsed, stage)
    elif gate_type == "validation":
        layer, fixes = _layer1_validation(parsed, stage)

    # ── Layer 2: 知识库搜索 ────────────────────────────────────────
    if not fixes:
        layer, fixes, needs_human = _layer2_knowledge(parsed, gate_type, stage)

    # ── Layer 3: 标记 needs_llm ────────────────────────────────────
    needs_llm = False
    if not fixes and not needs_human:
        layer = 3
        needs_llm = True

    # ── 构建 context (供 LLM 推理用) ───────────────────────────────
    context = _build_context(parsed, gate_type, stage)

    result = {
        "status": "ok",
        "gate_type": gate_type,
        "stage": stage,
        "fixes": fixes,
        "layer": layer,
        "needs_human": needs_human,
        "needs_llm": needs_llm,
        "summary": _summary_from_fixes(fixes, layer, needs_human, needs_llm),
        "context": context,
    }

    return json.dumps(result, ensure_ascii=False, indent=2)


# ── Layer 1 规则 ────────────────────────────────────────────────────────


def _layer1_guard(parsed: dict) -> tuple[int, list[dict]]:
    """从 guard check 结果读取 auto_fixes。"""
    fixes: list[dict] = []
    for f in parsed.get("auto_fixes", []):
        fixes.append({
            "parameter": f.get("param", "?"),
            "new_value": f.get("new_value"),
            "old_value": f.get("old_value"),
            "reason": f.get("reason", ""),
            "confidence": "high",
        })

    # 同时从 hard_failures 提取可修复的
    for hf in parsed.get("hard_failures", []):
        htype = hf.get("type", "")
        detail = hf.get("detail", "")
        # CFL 用 time_step 修复
        if "cfl" in htype.lower() or "cfl" in detail.lower():
            if not any(f["parameter"] == "time_step" for f in fixes):
                fixes.append({
                    "parameter": "time_step",
                    "new_value": None,  # LLM 决定具体值
                    "reason": f"CFL 不稳定: {detail[:100]}",
                    "confidence": "medium",
                })
        # NaN 可能需缩小时间步
        if "nan" in htype.lower():
            fixes.append({
                "parameter": "dt" if "palm" in hf.get("file", "") else "time_step",
                "new_value": None,
                "reason": f"NaN 检测到: {detail[:100]}",
                "confidence": "medium",
            })

    return 1, fixes


def _layer1_requirement(parsed: dict, stage: str) -> tuple[int, list[dict]]:
    """从 requirement check 结果推断修复方案。"""
    fixes: list[dict] = []
    errors = parsed.get("errors", [])
    details = parsed.get("details", {})

    for err in errors:
        if "缺失" in err or "missing" in err.lower():
            fixes.append({
                "parameter": "max_dom",
                "new_value": None,
                "reason": f"域缺失: {err[:100]}",
                "confidence": "medium",
            })
        if "时间间隔" in err or "dt" in err.lower():
            fixes.append({
                "parameter": "output_dt_sec" if stage == "palm" else "history_interval",
                "new_value": None,
                "reason": f"输出间隔不符合要求: {err[:100]}",
                "confidence": "medium",
            })

    # 变量缺失 → 检查 namelist
    missing_vars = details.get("missing_domains", [])
    if missing_vars and stage == "wrf":
        fixes.append({
            "parameter": "max_dom",
            "new_value": None,
            "reason": f"缺失域: {missing_vars}，需要检查 max_dom 和嵌套配置",
            "confidence": "medium",
        })

    unreadable = details.get("unreadable", [])
    if unreadable and stage == "wrf":
        fixes.append({
            "parameter": "io_form_history",
            "new_value": 1,
            "reason": f"不可读域: {unreadable}，建议使用 netCDF 经典格式 (io_form=1)",
            "confidence": "high",
        })

    return 1, fixes


def _layer1_validation(parsed: dict, stage: str) -> tuple[int, list[dict]]:
    """从 validate_output 结果读取 suggested_fixes。"""
    fixes: list[dict] = []
    diagnosis = parsed.get("diagnosis", {})
    for sf in diagnosis.get("suggested_fixes", []):
        tool_name = sf.get("tool", "")
        params = sf.get("params", {})
        for k, v in params.items():
            fixes.append({
                "parameter": k,
                "new_value": v,
                "reason": sf.get("reason", sf.get("diagnosis", "")),
                "confidence": sf.get("confidence", "medium"),
            })

    # 从 L2 plausibility 提取
    plaus = parsed.get("plausibility", {})
    if plaus.get("implausible", 0) > 0:
        if stage == "palm":
            fixes.append({
                "parameter": "dt",
                "new_value": None,
                "reason": f"L2 检查发现 {plaus['implausible']} 项 implausible，可能需要调整 dt 或摩擦参数",
                "confidence": "medium",
            })

    return 1, fixes


# ── Layer 2: 知识库检索 ──────────────────────────────────────────────


def _layer2_knowledge(
    parsed: dict, gate_type: str, stage: str
) -> tuple[int, list[dict], bool]:
    """知识库搜索匹配当前故障模式。"""
    fixes: list[dict] = []
    needs_human = False

    # 构建查询关键词
    keywords = []

    if gate_type == "guard":
        for hf in parsed.get("hard_failures", []):
            t = hf.get("type", "")
            d = hf.get("detail", "")
            keywords.append(t)
            for w in str(d).split():
                if len(w) > 3:
                    keywords.append(w)

    elif gate_type == "requirement":
        for err in parsed.get("errors", []):
            for w in str(err).split():
                if len(w) > 3:
                    keywords.append(w)

    elif gate_type == "validation":
        for chk in parsed.get("checks", []):
            if not chk.get("passed", True):
                keywords.append(chk.get("check_name", ""))
                keywords.append(chk.get("message", ""))

    if not keywords:
        return 2, fixes, True

    # 尝试搜索知识库
    try:
        from agent.tools.knowledge.tools import handle_search_knowledge

        query = " ".join(keywords[:8])
        result_str = handle_search_knowledge(query)
        result = json.loads(result_str)

        if result.get("match_count", 0) > 0:
            # 有匹配 → 解析匹配结果中的方案
            matched_results = result.get("results", [])
            for mr in matched_results[:3]:
                content = mr.get("content", "")
                lines = content.split("\n")
                for line in lines:
                    # 找包含"建议"或"fix"或"修改"的行
                    if any(kw in line for kw in ["建议", "fix", "修改", "设置", "调整"]):
                        fixes.append({
                            "parameter": "?",
                            "new_value": None,
                            "reason": f"知识库匹配 [{mr.get('file', '?')}]: {line.strip()[:120]}",
                            "confidence": "low",
                        })
    except Exception:
        pass

    if not fixes:
        needs_human = True

    return 2, fixes, needs_human


# ── 辅助 ────────────────────────────────────────────────────────────────


def _build_context(parsed: dict, gate_type: str, stage: str) -> dict:
    """构建供 LLM 推理的上下文。"""
    ctx: dict = {"gate_type": gate_type, "stage": stage}

    if gate_type == "guard":
        ctx["hard_failures"] = [
            {"type": f.get("type"), "detail": f.get("detail", "")[:100]}
            for f in parsed.get("hard_failures", [])
        ]
        ctx["soft_warnings"] = [
            {"type": w.get("type"), "detail": w.get("detail", "")[:100]}
            for w in parsed.get("soft_warnings", [])
        ]

    elif gate_type == "requirement":
        ctx["errors"] = parsed.get("errors", [])[:5]
        ctx["details"] = parsed.get("details", {})

    elif gate_type == "validation":
        ctx["summary"] = parsed.get("summary", "")
        ctx["failed_checks"] = [
            {"name": c.get("check_name"), "message": c.get("message", "")[:100]}
            for c in parsed.get("checks", []) if not c.get("passed", True)
        ]
        ctx["diagnosis"] = parsed.get("diagnosis", {})

    return ctx


def _summary_from_fixes(
    fixes: list, layer: int, needs_human: bool, needs_llm: bool
) -> str:
    if needs_human:
        return f"Layer {layer}: 无匹配，需人工介入"
    if needs_llm:
        return f"Layer {layer}: 前两层均无匹配，请 LLM 根据 context 推理修复方案"
    return f"Layer {layer}: 匹配到 {len(fixes)} 项修复方案"


# ── 工具 2: get_qloop_status ────────────────────────────────────────────

GET_QLOOP_STATUS_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {
            "type": "string",
            "description": "项目 ID",
        },
        "conversation_id": {
            "type": "string",
            "description": "Conversation ID",
        },
        "simulation_case_id": {
            "type": "string",
            "description": "SimulationCase ID",
        },
        "workflow_step_id": {
            "type": "string",
            "description": "WorkflowStep ID（可选，为空时读取当前 active workflow step）",
        },
    },
    "required": [],
}


@tool(name="get_qloop_status", show_result=True)
@log_tool("Q-Loop 状态")
def _handle_get_qloop_status(
    project_id: str = "",
    conversation_id: str = "",
    simulation_case_id: str = "",
    workflow_step_id: str = "",
) -> str:
    """查询当前 WorkflowStep 的质量闭环状态。"""
    # info("[tool calling]: get_qloop_status")
    from app.common.context import RuntimeContextManager
    from app.common.simulation_case import SimulationCaseManager
    from app.common.workflow_step import WorkflowStepManager

    if not project_id:
        return json.dumps({
            "status": "error",
            "error": "project_id is required when no runtime project context is available",
        }, ensure_ascii=False)

    if not simulation_case_id and conversation_id:
        context = RuntimeContextManager.get_context(project_id, conversation_id)
        if context is not None:
            simulation_case_id = str(context.simulation_case_id or "")
            workflow_step_id = workflow_step_id or str(context.workflow_step_id or "")
    if not simulation_case_id:
        return json.dumps({
            "status": "not_found",
            "qloop": None,
            "message": "当前 project/conversation 没有 active SimulationCase",
        }, ensure_ascii=False)

    simulation_case = SimulationCaseManager.get_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
    )
    if simulation_case is None:
        return json.dumps({
            "status": "not_found",
            "qloop": None,
            "message": "SimulationCase 不存在",
        }, ensure_ascii=False)

    if not workflow_step_id:
        workflow_step_id = simulation_case.active_workflow_step_id or ""

    steps = WorkflowStepManager.list_workflow_steps(
        project_id,
        conversation_id,
        simulation_case_id,
    )
    current_step = None
    if workflow_step_id:
        current_step = WorkflowStepManager.get_workflow_step(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )

    failed = [step for step in steps if step.lifecycle_status == "failed"]
    running = [step for step in steps if step.lifecycle_status in ("running", "in_progress")]
    pending = [step for step in steps if step.lifecycle_status == "pending"]

    return json.dumps({
        "status": "ok",
        "qloop": {
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": workflow_step_id,
            "simulation_case_status": simulation_case.lifecycle_status,
            "current_step": current_step.to_dict() if current_step else None,
            "failed_count": len(failed),
            "running_steps": [step.to_dict() for step in running],
            "failed_steps": [step.to_dict() for step in failed],
            "next_pending_step": pending[0].to_dict() if pending else None,
            "advice": (
                "存在失败 WorkflowStep，建议先调用 diagnose_failure 分析质量门结果，再进入对应 retry-management step。"
                if failed else
                "当前没有失败 WorkflowStep，无需进入 Q-Loop。"
            ),
        },
    }, ensure_ascii=False, indent=2)


# ── 导出工具列表 ─────────────────────────────────────────────────────

QLOOP_TOOLS = [
    _handle_diagnose_failure,
    _handle_get_qloop_status,
]
