"""WPAgent V4 — 手动 LLM 工具调用循环。

替换 Agno Agent.run() 黑盒，改为直接使用 OpenAI SDK，
手动管理消息历史和工具调度，实现：
- 每步后拿到控制权，可中断
- 昂贵操作前用户确认
- 中间状态可见
- 不依赖 Agno 内循环
"""

from __future__ import annotations

import json
import re
import logging
import os
import signal
import sys
import threading
import time as _time
from datetime import datetime
from pathlib import Path

import openai
from agno.tools.function import Function
from agno.tools import Toolkit as _Toolkit

from agent.events import set_emit as _set_emit
from agent.output import (
    info, debug, warn, error,
    ai_response,
    start_spinner, stop_spinner,
    flush_tool_batch,
    detail as _detail,
)

from agent.provider.base import Message, Response, ToolCall, ProviderConfig
from agent.provider.openai import OpenAIProvider
from agent.evolution.trace_store import TraceRecorder
from app.capabilities.task_routing import RouterInput, RuntimePreparation
from agent.tools.group_registry import collect_tools_for_groups

# 运行时强制约束：plan 校验和自动追踪。旧 _PLAN_STATE 仅作为迁移期兜底。
from agent.planning.planner import _PLAN_STATE
from agent.planning.tracker import auto_complete_step, build_next_step_hint
from app.common.context import RuntimeContextManager
from app.common.plan import PlanManager


MAX_TOOL_ROUNDS = 99999
"""单次 run() 中最多工具调用轮数。防止无限循环。"""

# 不需要 plan 就可以直接调用的工具（状态管理类 + 信息收集类）
# 执行类工具必须先有 active plan。
_ALWAYS_ALLOWED_TOOLS = {
    # 新架构：case / plan / artifact / status
    "create_case", "get_case_info", "list_cases", "update_case_status",
    "create_plan", "get_plan", "list_plans", "get_active_plan",
    "update_plan_step", "update_plan_status", "reflect_on_plan",
    "register_artifact", "get_artifact", "list_artifacts", "verify_artifact",
    "get_case_status", "get_workflow_status",
    "set_active_case", "get_active_case",
    "create_job", "get_job_status", "list_jobs", "update_job_status", "cancel_job",
    "remote_connection_status", "check_remote_env",
    # 旧规划工具迁移期兜底
    "decompose_task", "get_plan_status", "update_step_status", "reflect_on_completion",
    # 信息收集
    "query_knowledge", "search_knowledge", "list_knowledge",
    "read_file", "ssh_execute",
    "check_data_source", "list_trials",
    # 进化系统只读/评测操作。发布和回滚不注册为 LLM 工具。
    "list_evolution_candidates", "list_skills", "match_skills",
    "evaluate_evolution_candidate",
}


# 需要用户确认的昂贵/危险操作
# 当前为空（保留结构，后续启用只需将工具名加入集合）
# 例：EXPENSIVE_TOOLS = {"run_wrf", "upload_data"}
EXPENSIVE_TOOLS: set[str] = set()

_RE_DSL = re.compile(
    r'<DSML\s+tool_calls>\s*</tool_calls>|<DSML\s+tool_calls>.*?</tool_calls>'
    r'|<tool_calls>|</tool_calls>'
    r'|<invoke\s+name="[^"]*"\s*/>|<invoke\s+name="[^"]*"\s*>|</invoke>'
    r'|<parameter\s+[^>]*/>|<parameter\s+[^>]*>.*?</parameter>'
    r'|\[\w+\s*\([^)]*\)\]',
    re.DOTALL,
)
"""匹配 LLM 输出的 DSL 工具调用标记（如 <DSML tool_calls>/<invoke name="..."> 或 [tool_name(args)]）。"""

# 文本工具调用检测 —— 匹配方括号风格 [tool_name(arg=val, ...)]
_RE_TEXT_TOOL = re.compile(r'\[\s*(\w+)\s*\(([^)]*)\)\s*\]')

# 文本工具调用最大重试次数
_TEXT_TOOL_MAX_RETRIES = 2


def _strip_dsl_markup(text: str) -> str:
    """移除 LLM 回复中混入的 DSL 工具调用文本（如 <invoke name="check_palm_job">）。"""
    cleaned = _RE_DSL.sub("", text)
    cleaned = re.sub(r'\n{3,}', '\n\n', cleaned).strip()
    return cleaned


def _analyze_and_enhance(tool_name: str, result_str: str, tool_input: dict) -> str | None:
    """工具失败时自动调用 error_analyzer，在结果中附加修复建议。

    如果工具返回结果包含 error/status=failed，调用 error_analyzer.analyze_tool_error()
    并将分析结果（category、suggested_fix、suggested_params）注入到返回 JSON 中。

    Returns:
        增强后的 result_str，或 None（不需要增强时）
    """
    import json as _json

    try:
        result = _json.loads(result_str)
    except (_json.JSONDecodeError, TypeError):
        return None  # 非 JSON 结果不分析

    if not isinstance(result, dict):
        return None

    # 只分析失败的结果
    is_error = (
        result.get("status") in ("failed", "error", "rejected")
        or "error" in result
        or ("valid" in result and result.get("valid") is False)
    )
    if not is_error:
        return None

    error_msg = result.get("error") or result.get("message") or ""
    if not error_msg and result.get("errors"):
        error_msg = "; ".join(result["errors"][:3])
    if not error_msg:
        return None

    try:
        from app.functions.error_analyzer import analyze_tool_error

        analysis = analyze_tool_error(tool_name, error_msg, {
            **tool_input,
            "result": result,
        })
        # 只附加有实际建议的分析结果
        if analysis.get("suggested_fix") or analysis.get("suggested_params"):
            result["_error_analysis"] = {
                "category": analysis["category"],
                "severity": analysis["severity"],
                "fix": analysis["suggested_fix"],
                "suggested_params": analysis["suggested_params"],
                "needs_human": analysis["needs_human"],
            }
            return _json.dumps(result, ensure_ascii=False)
    except ImportError:
        pass

    return None


def _add_tool_summary(tool_name: str, result_str: str) -> str | None:
    """为工具结果添加 _llm_summary 摘要字段。

    解析 JSON，调用 summarizer 生成短摘要并注入，保持原始数据完整。
    """
    import json as _json

    try:
        result = _json.loads(result_str)
    except (_json.JSONDecodeError, TypeError):
        return None

    if not isinstance(result, dict):
        return None
    if "_llm_summary" in result:
        return None  # 已有摘要

    try:
        from app.functions.tool_output_summarizer import summarize_tool_result
        summary = summarize_tool_result(tool_name, result)
        if summary:
            result["_llm_summary"] = summary
            return _json.dumps(result, ensure_ascii=False)
    except ImportError:
        pass

    return None


class WpaAgent:
    """手动 LLM 工具调用循环。

    Usage:
        agent = WpaAgent(api_key, model, base_url, system_prompt, tools)
        agent.run("成都区域 WRF 模拟 4层嵌套")
    """

    def __init__(
        self,
        api_key: str,
        model: str,
        base_url: str,
        system_prompt: str,
        tools: list,
        memory_dir: str = "",
        event_callback=None,
    ):
        # ── 1. 提取工具 Function 对象，作为全量工具仓库 ───────────────────
        self._all_tools: dict[str, Function] = {}
        for t in tools:
            if isinstance(t, Function):
                self._all_tools[t.name] = t
            elif isinstance(t, _Toolkit):
                for fn in t.get_functions():
                    self._all_tools[fn.name] = fn

        # ── 2. 本轮 active tools 由 RuntimePreparation 动态选择 ───────────
        self._tools: dict[str, Function] = {}
        self._tool_schemas: list[dict] = []
        self._active_tool_group_names: list[str] = []
        self._runtime_preparation = RuntimePreparation()

        tool_names = list(self._all_tools.keys())
        from agent.planning.validators import update_tool_list
        update_tool_list(tool_names)
        debug(f"工具仓库已加载: {len(tool_names)} 个")
        debug(f"工具仓库列表: {', '.join(sorted(tool_names))}")

        # ── 3. 初始化 LLM provider ─────────────────────────────────────
        _log_dir = Path(memory_dir).parent / "logs" if memory_dir else Path.cwd() / "data" / "logs"
        _log_dir.mkdir(parents=True, exist_ok=True)

        cfg = ProviderConfig(
            provider="openai",
            model=model,
            api_key=api_key,
            base_url=base_url,
            max_tokens=16384,
            temperature=0.7,
            system_prompt=system_prompt,
        )
        self._provider = OpenAIProvider(cfg)

        # ── 4. 消息历史（同进程内跨 run() 持久） ──────────────────────
        self._messages: list[Message] = []

        # ── 5. 模式管理 ──────────────────────────────────────────────────
        self._base_system_prompt = system_prompt  # 原始提示词，用于模式切换
        self._active_system_prompt = system_prompt
        self._mode = "normal"                     # normal | qa

        # ── 6. 中断信号 ────────────────────────────────────────────────
        self._interrupted = threading.Event()
        self._setup_interrupt_handlers()

        # ── 7. 文本工具调用重试计数器 ────────────────────────────────────
        self._text_tool_retries = 0

        # ── 7. 事件回调（SSE/前端通知） ───────────────────────────────
        self._event_callback = event_callback
        self._confirm_callback = None  # 外部可设置为 callable(tc) → bool

        # ── 8. 当前工具上下文（用于 thinking 事件关联） ──────────────
        self._current_tool_call_id: str | None = None
        self._current_tool_name: str | None = None
        self._trace_recorder: TraceRecorder | None = None
        self._last_preparation = None
        self._active_project_id: str | None = None
        self._active_case_id: str | None = None

    # ── 事件发送 ──────────────────────────────────────────────────────────

    def _emit(self, event_type: str, data=None):
        """发送事件到回调（如果已注册）。

        thinking 事件自动注入当前工具上下文（tool_call_id / tool），
        使前端能将运行时日志精确路由到对应工具条目。
        """
        d = data or {}
        if self._trace_recorder:
            try:
                self._trace_recorder.event(event_type, d)
            except Exception:
                pass
        if self._event_callback:
            if event_type == "thinking":
                d.setdefault("tool_call_id", self._current_tool_call_id)
                d.setdefault("tool", self._current_tool_name)
            self._event_callback({"type": event_type, "data": d})

    # ── 公开接口 ──────────────────────────────────────────────────────────

    def run(self, user_input_str: str, project_id: str = "") -> str:
        """执行一次 AI 对话，包含可能的多次工具调用。

        流程:
          1. 追加用户消息
          2. 循环调用 LLM → 工具执行 → 再调 LLM → ...
          3. 直到 LLM 纯文本回复或达到最大轮数
          4. 注入上下文压缩摘要
          5. 返回 LLM 最终回复文本

        Args:
            user_input_str: 用户输入文本
            project_id: 当前项目 ID（写入 _TRIAL_STATE["_project_id"]）
        """

        # 重置中断标志
        self._interrupted.clear()
        if project_id:
            self._active_project_id = project_id
            try:
                context = RuntimeContextManager.get_context(project_id)
                active_case_id = context.get("active_case_id")
                if active_case_id:
                    self._active_case_id = str(active_case_id)
            except Exception:
                pass

        # 基于用户输入动态选择 Skill 和 tool group
        self._prepare_runtime(user_input_str)

        # 注入 project_id 到工具上下文（供 case_id 自动注入）
        if project_id:
            try:
                from agent.tools.wrf_tools import _TRIAL_STATE
                _TRIAL_STATE["_project_id"] = project_id
            except ImportError:
                pass

        # 追加用户消息
        self._messages.append(Message(role="user", content=user_input_str))

        # 为本轮执行创建结构化 Trace。只记录 prompt/schema 哈希，不保存 API key。
        self._trace_recorder = TraceRecorder(
            project_id=project_id or "default",
            user_input=user_input_str,
            model=self._provider.config.model,
            provider=self._provider.config.provider,
            system_prompt=self._provider.config.system_prompt,
            tool_schemas=self._tool_schemas,
        )
        try:
            from agent.tools.wrf_tools import _TRIAL_STATE
            _TRIAL_STATE["_trace_run_id"] = self._trace_recorder.run_id
        except ImportError:
            pass
        self._emit("trace_started", {
            "run_id": self._trace_recorder.run_id,
            "project_id": project_id or "default",
        })

        # 执行工具循环
        start_spinner()
        _t0 = _time.time()

        try:
            content = self._run_loop()
        except Exception as exc:
            if self._trace_recorder:
                self._trace_recorder.finalize("failed", error=str(exc))
            raise
        finally:
            stop_spinner()

        elapsed = _time.time() - _t0
        debug(f"Agent.run() 耗时 {elapsed:.1f}s")

        # 上下文压缩
        try:
            self._inject_context_summary()
        except Exception as e:
            warn(f"上下文压缩失败: {e}")

        # 显示 AI 回复
        content = content or ""
        if content:
            ai_response(content)

        # 发送最终事件
        trace_run_id = self._trace_recorder.run_id if self._trace_recorder else ""
        if self._trace_recorder:
            trace_status = "interrupted" if "【用户中断】" in content else "completed"
            self._trace_recorder.finalize(trace_status, final_response=content)
            if trace_status == "completed":
                try:
                    from agent.evolution.distiller import ExperienceDistiller
                    candidate = ExperienceDistiller().distill(
                        self._trace_recorder.project_id,
                        self._trace_recorder.run_id,
                    )
                    if candidate:
                        self._emit("evolution_candidate", {
                            "candidate_id": candidate["id"],
                            "status": candidate["status"],
                        })
                except Exception as exc:
                    debug(f"Trace 经验提炼跳过: {exc}")
        self._emit("final", {"text": content, "trace_run_id": trace_run_id})

        return content

    def _prepare_runtime(self, user_input_str: str) -> None:
        """基于 Router/SkillLoader/ToolGroupRegistry 准备本轮 runtime。"""
        router_input = RouterInput(
            user_message=user_input_str,
            conversation_summary=self._latest_context_summary(),
        )
        preparation = self._runtime_preparation.prepare(router_input)
        self._last_preparation = preparation

        selected_tools = collect_tools_for_groups(preparation.tool_group_names())
        self._tools = {
            tool.name: tool
            for tool in selected_tools
            if tool.name in self._all_tools
        }
        self._tool_schemas = [
            {"type": "function", "function": fn.to_dict()}
            for fn in self._tools.values()
        ]
        self._active_tool_group_names = preparation.tool_group_names()

        from agent.planning.validators import update_tool_list
        update_tool_list(list(self._tools.keys()))

        prompt_parts = [self._base_system_prompt]
        if preparation.top_level_prompt_context:
            prompt_parts.append(preparation.top_level_prompt_context)
        self._active_system_prompt = "\n\n".join(part for part in prompt_parts if part)
        self._apply_mode_prompt()

        debug(
            "RuntimePreparation: "
            f"intent={preparation.intent} "
            f"skills={preparation.top_level_skill_names()} "
            f"groups={self._active_tool_group_names} "
            f"tools={len(self._tools)}"
        )
        self._emit("runtime_prepared", preparation.to_dict())

    def _latest_context_summary(self) -> str:
        """返回最近一次压缩摘要，用于 Router 上下文。"""
        for message in reversed(self._messages):
            if message.role == "system" and isinstance(message.content, str):
                if message.content.startswith("[上下文摘要]"):
                    return message.content
        return ""

    def _apply_mode_prompt(self) -> None:
        """将当前 mode 应用到 active system prompt。"""
        if self._mode == "qa":
            self._provider.config.system_prompt = (
                self._active_system_prompt
                + "\n\n## 当前模式：问答\n仅回答用户问题，不要调用执行类工具。如果需要查看状态，可以使用 get_active_plan 或 get_case_status。"
            )
        else:
            self._provider.config.system_prompt = self._active_system_prompt

    def _remember_ids_from_mapping(self, data: dict | None) -> None:
        """从 tool input/result 中记录当前 project_id/case_id。"""
        if not isinstance(data, dict):
            return
        project_id = data.get("project_id")
        case_id = data.get("case_id")
        if isinstance(project_id, str) and project_id:
            self._active_project_id = project_id
        if isinstance(case_id, str) and case_id:
            self._active_case_id = case_id
        for key in ("case", "plan", "artifact", "runtime_context"):
            nested = data.get(key)
            if isinstance(nested, dict):
                self._remember_ids_from_mapping(nested)
        active_case_id = data.get("active_case_id")
        if isinstance(active_case_id, str) and active_case_id:
            self._active_case_id = active_case_id

    def _has_active_execution_plan(self, tool_input: dict | None = None) -> bool:
        """判断执行类工具是否有可依附的 active plan。"""
        if any(p.get("status") == "in_progress" for p in _PLAN_STATE.values()):
            return True

        tool_input = tool_input or {}
        project_id = tool_input.get("project_id") or self._active_project_id
        case_id = tool_input.get("case_id") or self._active_case_id
        if not project_id or not case_id:
            return False

        try:
            return PlanManager.get_active_plan(str(project_id), str(case_id)) is not None
        except Exception:
            return False

    def _build_runtime_progress_hint(self) -> str:
        """构建新 plan 优先的进度提示。"""
        if self._active_project_id and self._active_case_id:
            try:
                plan = PlanManager.get_active_plan(
                    self._active_project_id,
                    self._active_case_id,
                )
                if plan:
                    completed = sum(1 for s in plan.stages if s.status == "completed")
                    failed = sum(1 for s in plan.stages if s.status == "failed")
                    total = len(plan.stages)
                    parts = [
                        f"计划 {plan.plan_id}: {completed}/{total} 个 stage 完成",
                    ]
                    if failed:
                        parts.append(f"{failed} 个 stage 失败")
                    if plan.current_stage:
                        parts.append(f"当前 stage: {plan.current_stage}")
                    return " | ".join(parts)
            except Exception:
                pass

        if _PLAN_STATE:
            return build_next_step_hint(dict(_PLAN_STATE))
        return ""

    # ── 手动工具调用循环 ──────────────────────────────────────────────────

    def _run_loop(self) -> str:
        """LLM ↔ 工具执行 循环。

        温度策略：工具调用轮次使用 temperature=0.1 确保确定性工具选择，
        最终回复轮次使用 0.7 保持回复自然度。
        具体实现：前 N-1 轮用 0.1，检测到无 tool_calls（最终回复）时
        用完整上下文重新以 0.7 生成回复。
        """
        display_reasoning = True
        LOOP_TEMPERATURE = 0.1

        # ── 清理上轮残留的孤立 tool_calls（中断等场景导致） ──
        self._cleanup_orphan_tool_calls()
        # 重置文本工具调用重试计数器（每次 run_loop 独立计数）
        self._text_tool_retries = 0

        for _round in range(1, MAX_TOOL_ROUNDS + 1):
            # ── a) 调用 LLM ──────────────────────────────────
            start_spinner()
            self._emit("llm_start")
            try:
                response = self._provider.chat(
                    messages=self._messages,
                    tools=self._tool_schemas,
                    temperature=LOOP_TEMPERATURE,
                )
            except openai.APITimeoutError:
                self._emit("error", {"message": "API 超时"})
                if _round < MAX_TOOL_ROUNDS:
                    info("API 超时，继续重试...")
                    continue
                return "API 超时，已终止"
            except openai.APIConnectionError as e:
                msg = f"API 连接错误: {e}"
                self._emit("error", {"message": msg})
                warn(msg)
                return msg
            except Exception as e:
                msg = f"LLM 调用异常: {e}"
                self._emit("error", {"message": msg})
                error(msg)
                return msg

            # ── c) 显示 reasoning_content（DeepSeek 思维链） ─────────
            if display_reasoning and response.reasoning_content:
                self._emit("reasoning", {"text": response.reasoning_content})
                display_reasoning = False

            # ── d) 记录助理消息 ────────────────────────────────────────
            assistant_msg = Message(
                role="assistant",
                content=response.content,
                tool_calls=response.tool_calls,
                reasoning_content=response.reasoning_content,
            )
            self._messages.append(assistant_msg)

            # 推送 LLM 回复文本（非空时）
            if response.content:
                self._emit("thinking", {"text": _strip_dsl_markup(response.content)})

            # ── e) 无工具调用 → LLM 说完了 ────────────────────────────
            if not response.tool_calls:
                flush_tool_batch()
                content = _strip_dsl_markup(response.content or "")

                # 检查是否以文本形式模拟了工具调用（如 [tool_name(args)]）
                text_tool_match = _RE_TEXT_TOOL.search(content) if content else None
                if text_tool_match and self._text_tool_retries < _TEXT_TOOL_MAX_RETRIES:
                    self._text_tool_retries += 1
                    tool_name = text_tool_match.group(1)
                    warn(f"检测到文本工具调用 '{tool_name}'（第 {self._text_tool_retries}/{_TEXT_TOOL_MAX_RETRIES} 次），正在纠正...")
                    # 移除当前错误的 assistant 消息，不让其进入历史
                    if self._messages and self._messages[-1].role == "assistant":
                        self._messages.pop()
                    # 追加纠正提示
                    self._messages.append(Message(
                        role="system",
                        content=f"【纠正】你刚刚以文本形式输出了 [{tool_name}(...)] 而不是通过实际的 function calling 机制调用工具。"
                                f"请使用正确的 function calling 调用 {tool_name}，不要在回复文本中写 [tool_name(args)]。",
                    ))
                    self._emit("thinking", {
                        "text": f"[纠正文本工具调用: {tool_name}，正在重试...]",
                    })
                    continue

                # 重试耗尽，回退为正常文本回复
                if text_tool_match:
                    warn(f"文本工具调用重试 {_TEXT_TOOL_MAX_RETRIES} 次后仍未纠正，放弃重试")
                    self._text_tool_retries = 0

                # 提取原始回复中的图片 markdown（![...](...)），
                # 防止第二个 LLM 调用丢弃图片引用
                orig_images = re.findall(r'!\[.*?\]\(.*?\)', content)
                # 如果有正文内容，用 temperature=0.7 重新生成最终回复
                # 以提升自然度和可读性（工具选择阶段用 0.1 确保确定性，
                # 回复生成阶段用 0.7 释放语言能力）
                if content:
                    try:
                        final_response = self._provider.chat(
                            messages=self._messages,
                            tools=None,  # 不提供工具，强制 LLM 纯文本回复
                            temperature=0.7,
                        )
                        final_content = _strip_dsl_markup(final_response.content or "")
                        if final_content:
                            # 自动补回原始回复中的图片 markdown（如未被 final_content 包含）
                            if orig_images:
                                missing = [img for img in orig_images if img not in final_content]
                                if missing:
                                    final_content += "\n\n" + "\n".join(missing)
                            # 替换助理消息中的内容（保留 tool_calls 记录）
                            self._messages[-1] = Message(
                                role="assistant",
                                content=final_content,
                                reasoning_content=response.reasoning_content,
                            )
                            self._emit("response", {"text": final_content})
                            self._text_tool_retries = 0
                            return final_content
                    except Exception:
                        pass  # 0.7 调用失败，回退使用 0.1 的原始回复
                self._text_tool_retries = 0
                return _strip_dsl_markup(content)

            # ── f) 处理工具调用 ────────────────────────────────────────
            for i, tc in enumerate(response.tool_calls):
                # 中断检查：补全剩余 tool_calls 的 skipped 消息
                if self._interrupted.is_set():
                    self._emit("interrupted")
                    info("用户中断了操作")
                    self._messages.append(self._make_tool_msg(
                        tc, "用户中断了操作",
                    ))
                    for _r in response.tool_calls[i+1:]:
                        self._messages.append(self._make_tool_msg(
                            _r, json.dumps({"status": "skipped", "reason": "用户中断了操作"}),
                        ))
                    return "【用户中断】"

                # QA 模式保护：问答模式下只允许查看计划状态
                if self._mode == "qa" and tc.name not in ("get_active_plan", "get_case_status"):
                    self._emit("tool_skip", {"tool": tc.name, "reason": "问答模式"})
                    warn(f"问答模式下跳过工具: {tc.name}")
                    self._messages.append(self._make_tool_msg(
                        tc, json.dumps({"status": "skipped", "reason": "问答模式下不执行工具"}),
                    ))
                    continue

                # Plan 校验：执行类工具需要活跃 plan（Rule A）
                if tc.name not in _ALWAYS_ALLOWED_TOOLS:
                    if not self._has_active_execution_plan(tc.input):
                        self._emit("tool_skip", {"tool": tc.name, "reason": "无活跃 plan"})
                        warn(f"无活跃 plan，拒绝执行: {tc.name}")
                        self._messages.append(self._make_tool_msg(
                            tc, json.dumps({
                                "status": "rejected",
                                "reason": "没有活跃的计划。请先调用 create_case 和 create_plan 创建 case 级 active plan，然后再执行具体工具。",
                            }, ensure_ascii=False),
                        ))
                        continue

                # 昂贵操作确认
                if tc.name in EXPENSIVE_TOOLS:
                    if not self._confirm_tool(tc):
                        self._emit("tool_skip", {"tool": tc.name, "reason": "用户取消"})
                        info(f"用户取消了: {tc.name}")
                        self._messages.append(self._make_tool_msg(
                            tc, "用户取消了此操作",
                        ))
                        continue

                # 查找并执行工具
                fn = self._tools.get(tc.name)
                if fn is None:
                    self._emit("tool_error", {"tool": tc.name, "error": "未知工具"})
                    warn(f"LLM 调用了未知工具: {tc.name}")
                    self._messages.append(self._make_tool_msg(
                        tc, json.dumps({"status": "error", "error": f"未知工具: {tc.name}"}),
                    ))
                    continue

                # 发送工具开始事件（含唯一 ID 供 thinking 关联）
                self._emit("tool_start", {
                    "tool": tc.name,
                    "input": dict(tc.input) if tc.input else {},
                    "tool_call_id": tc.id,
                })
                if self._trace_recorder:
                    try:
                        self._trace_recorder.tool_start(tc.id, tc.name, dict(tc.input) if tc.input else {})
                    except Exception:
                        pass

                try:
                    _set_emit(self._emit)
                    self._current_tool_call_id = tc.id
                    self._current_tool_name = tc.name
                    try:
                        result = fn.entrypoint(**tc.input)
                        result_str = str(result) if result is not None else ""
                    except Exception as e:
                        error(f"工具 {tc.name} 执行异常: {e}")
                        result_str = json.dumps({"status": "error", "error": str(e)})
                finally:
                    self._current_tool_call_id = None
                    self._current_tool_name = None
                    _set_emit(None)

                # 自动错误分析：失败时附加修复建议
                try:
                    _enhanced = _analyze_and_enhance(tc.name, result_str, tc.input)
                    if _enhanced is not None:
                        result_str = _enhanced
                except Exception:
                    pass  # 分析失败不影响主流程

                # 自动摘要：为 LLM 提取关键信息
                try:
                    _summarized = _add_tool_summary(tc.name, result_str)
                    if _summarized is not None:
                        result_str = _summarized
                except Exception:
                    pass  # 摘要失败不影响主流程

                self._remember_ids_from_mapping(tc.input)
                try:
                    _result_for_ids = json.loads(result_str)
                    if isinstance(_result_for_ids, dict):
                        self._remember_ids_from_mapping(_result_for_ids)
                except Exception:
                    pass

                self._messages.append(self._make_tool_msg(tc, result_str))

                # 发送工具结束事件
                _is_error = False
                try:
                    _parsed = json.loads(result_str)
                    if isinstance(_parsed, dict) and _parsed.get("status") in ("failed", "error", "rejected"):
                        _is_error = True
                except Exception:
                    pass
                self._emit("tool_end", {
                    "tool": tc.name,
                    "status": "error" if _is_error else "success",
                })
                if self._trace_recorder:
                    try:
                        _trace_output = json.loads(result_str)
                    except Exception:
                        _trace_output = result_str
                    try:
                        self._trace_recorder.tool_end(
                            tc.id,
                            "error" if _is_error else "success",
                            _trace_output,
                        )
                    except Exception:
                        pass

                # 自动追踪：工具名匹配 plan step 时标记 completed（Rule B）
                if tc.name not in _ALWAYS_ALLOWED_TOOLS:
                    try:
                        auto_complete_step(tc.name)
                    except Exception:
                        pass

            # 中断后不再继续循环
            if self._interrupted.is_set():
                return "【用户中断】"

            # 本轮全部工具执行完毕 → 注入 plan 进度和下一步提示（Rule C）
            _next_hint = self._build_runtime_progress_hint()
            if _next_hint:
                self._messages.append(Message(
                    role="user",
                    content=f"[系统进度] {_next_hint}",
                ))
                self._emit("plan_update", {"hint": _next_hint})

            # 本轮工具已全部执行完，继续下一轮（让 LLM 处理工具结果 + 进度提示）
            continue

        warn(f"达到最大工具调用轮数限制 ({MAX_TOOL_ROUNDS})")
        return "【达到最大轮数限制，自动终止】"

    # ── 工具消息辅助 ──────────────────────────────────────────────────────

    @staticmethod
    def _make_tool_msg(tc: ToolCall, content: str) -> Message:
        return Message(
            role="tool",
            tool_call_id=tc.id,
            name=tc.name,
            content=content,
        )

    def _cleanup_orphan_tool_calls(self):
        """清理消息历史中因中断等导致的孤立 tool_calls。

        如果最近的 assistant 消息有 tool_calls 但缺少对应的 tool 回应，
        补全 skipped 消息，防止下轮 API 调用时 400 拒绝。
        """
        for i in range(len(self._messages) - 1, -1, -1):
            m = self._messages[i]
            if m.role == "assistant" and m.tool_calls:
                tool_ids = {tc.id for tc in m.tool_calls}
                found = set()
                for j in range(i + 1, len(self._messages)):
                    if self._messages[j].role == "tool" and self._messages[j].tool_call_id in tool_ids:
                        found.add(self._messages[j].tool_call_id)
                missing = tool_ids - found
                if missing:
                    for mid in missing:
                        tc = next(x for x in m.tool_calls if x.id == mid)
                        self._messages.append(self._make_tool_msg(
                            tc, json.dumps({"status": "skipped", "reason": "清理残留的孤立工具调用"}),
                        ))
                    debug(f"清理了 {len(missing)} 个孤立 tool_call")
                break  # 只检查最近的 assistant 消息
            break  # 空消息列表时直接退出

    # ── 昂贵操作确认 ──────────────────────────────────────────────────────

    def _confirm_tool(self, tc: ToolCall) -> bool:
        """提示用户确认是否执行此工具。

        优先使用外部 confirm_callback（SSE/API 模式），
        回退到 stdin 交互（CLI 模式）。
        """
        # 外部回调（SSE 模式）
        if self._confirm_callback:
            return self._confirm_callback(tc)

        # CLI 模式：stdin 交互
        params = tc.input or {}
        summary_parts = []
        for k, v in params.items():
            sv = str(v)
            if len(sv) > 60:
                sv = sv[:57] + "..."
            summary_parts.append(f"{k}={sv}")
        param_str = ", ".join(summary_parts) if summary_parts else ""

        prompt = f"执行 {tc.name}"
        if param_str:
            prompt += f" ({param_str})"
        prompt += "? (y/N): "

        try:
            stop_spinner()
            sys.stdout.write("\n  " + prompt)
            sys.stdout.flush()
            reply = sys.stdin.readline().strip().lower()
            start_spinner()
            return reply in ("y", "yes")
        except (EOFError, KeyboardInterrupt):
            start_spinner()
            return False

    # ── 上下文压缩 ────────────────────────────────────────────────────────

    def _inject_context_summary(self):
        """注入 Plan/Trial/错误摘要到消息历史，防止长对话丢失关键信息。

        在每次 run() 完成后调用，将结构化摘要作为 system message 注入，
        下一轮 LLM 调用时自动读取。
        """
        _plan_state = {}
        _tool_cache = {}

        try:
            from agent.planning.planner import _PLAN_STATE as _ps
            _plan_state = dict(_ps)
        except ImportError:
            pass

        try:
            from agent.tools.wrf_tools import _TRIAL_STATE as _ts
            _tool_cache = dict(_ts.get("_tool_cache", {}))
        except ImportError:
            pass

        if not _plan_state and not _tool_cache:
            return

        try:
            from agent.context.compressor import build_context_summary
            # 将消息历史转为 dict 列表用于错误提取
            _msg_dicts = [m.to_dict() if hasattr(m, 'to_dict') else m for m in self._messages[-50:]]
            summary = build_context_summary(_plan_state, _tool_cache, _msg_dicts)

            # 实际注入到消息历史（使用 user role，兼容性更好）
            self._messages.append(Message(
                role="user",
                content=f"[上下文摘要]\n{summary}",
            ))
            _detail("上下文已注入（保持对话连续性）")
        except Exception:
            pass

    # ── 消息历史管理 ──────────────────────────────────────────────────────

    # MAX_HISTORY 已移除：不裁剪消息历史，避免拆散 tool_calls ↔ tool 响应对。
    # 模型上下文窗口（128K tokens）远大于正常 WRF 任务的对话量。
    # 超出时 API 会返回清晰的 context length 错误，不会导致崩溃循环。

    # ── 中断处理 ──────────────────────────────────────────────────────────

    def _setup_interrupt_handlers(self):
        """注册中断信号处理器。"""
        # SIGINT (Ctrl+C) 处理器
        def _on_sigint(signum, frame):
            self._interrupted.set()
            # 恢复默认行为，防止再次 Ctrl+C 时无响应
            signal.signal(signal.SIGINT, signal.default_int_handler)

        try:
            signal.signal(signal.SIGINT, _on_sigint)
        except (ValueError, AttributeError):
            pass  # Windows 上某些信号不可用

    def interrupt(self):
        """供外部调用的中断方法。"""
        self._interrupted.set()

    @property
    def is_interrupted(self) -> bool:
        return self._interrupted.is_set()

    # ── 模式切换 ──────────────────────────────────────────────────────────

    def set_mode(self, mode: str):
        """设置运行模式。

        Args:
            mode: 'normal' = 正常执行工具, 'qa' = 仅回答问题不调工具
        """
        self._mode = mode
        self._apply_mode_prompt()
