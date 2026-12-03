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
import inspect
import logging
import os
import threading
import time as _time
from datetime import datetime
from pathlib import Path
import ast

from agno.tools.function import Function
from agno.tools import Toolkit as _Toolkit

from agent.events import set_emit as _set_emit
from agent.output import (
    info, debug, warn, error,
    ai_response,
    start_spinner, stop_spinner,
)

from agent.provider.base import Message, Response, ToolCall, ProviderConfig
from agent.provider.openai import OpenAIProvider
from agent.runtime_core.confirmations import confirm_tool
from agent.runtime_core.capability_loading import (
    ActiveCapabilityState,
    CapabilityTransition,
    build_capability_transition,
)
from agent.runtime_core.context_compaction import (
    ContextCompactionConfig,
    ContextCompactor,
)
from agent.runtime_core.events import emit_reasoning_once, emit_runtime_event
from agent.runtime_core.final_responses import (
    handle_final_response,
    strip_dsl_markup,
)
from agent.runtime_core.lifecycle_context import (
    RUNTIME_CONTEXT_MARKER,
    RuntimeLifecycleState,
    build_runtime_context_snapshot,
    initialize_lifecycle_state,
    lifecycle_state_to_dict,
    normalize_lifecycle_id,
    persist_lifecycle_state,
    remember_lifecycle_ids,
    sanitize_lifecycle_state,
)
from agent.runtime_core.interrupts import setup_interrupt_handlers
from agent.runtime_core.llm_calls import call_llm_round
from agent.runtime_core.messages import (
    append_assistant_response,
    cleanup_orphan_tool_calls,
)
from agent.runtime_core.optimization_closure import (
    assess_optimization_closure,
    finalize_optimization_workflow,
    optimization_publication_error,
)
from agent.runtime_core.preparation import prepare_runtime_for_input
from agent.runtime_core.run_finalization import finalize_run
from agent.runtime_core.repetition_guard import RuntimeRepetitionGuard
from agent.runtime_core.tool_execution import (
    emit_tool_end,
    emit_tool_start,
    execute_tool_function,
    make_tool_message,
)
from agent.runtime_core.tool_results import (
    postprocess_tool_result,
)
from agent.runtime_core.tracing import start_trace
from agent.runtime_core.workflow_recovery import (
    block_active_workflow_step_for_tool_error,
)
from app.common.state import StateManager
from app.skills.loader import SkillLoader


MAX_TOOL_ROUNDS = 256
"""单次 run() 中最多工具调用轮数。防止无限循环。"""

# 需要用户确认的昂贵/危险操作
# 当前为空（保留结构，后续启用只需将工具名加入集合）
# 例：EXPENSIVE_TOOLS = {"run_wrf", "upload_data"}
EXPENSIVE_TOOLS: set[str] = set()

def _load_system_prompt() -> str:
    return (Path(__file__).resolve().parent.parent / "config" / "system_prompt.md").read_text(encoding="utf-8")


def _unsatisfied_workflow_step_dependencies(target, steps) -> list[str]:
    """返回尚未完成的前置步骤 ID，供 Runtime 阶段对齐做保守判断。"""
    statuses = {
        step.workflow_step_id: step.lifecycle_status
        for step in steps
    }
    return [
        dependency_id
        for dependency_id in target.depends_on_step_ids
        if statuses.get(dependency_id) not in {"completed", "skipped"}
    ]


class WPAgent:
    """手动 LLM 工具调用循环。

    Usage:
        agent = WPAgent(api_key, model, base_url, system_prompt, tools)
        agent.run("成都区域 WRF 模拟 4层嵌套")
    """

    def __init__(
        self,
        api_key: str,
        model: str | None = None,
        base_url: str | None = None,
        system_prompt: str = "",
        tools: list | None = None,
        provider: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        context_window: int | None = None,
        compact_trigger_ratio: float | None = None,
        compact_target_ratio: float | None = None,
        memory_dir: str = "",
        event_callback=None,
    ):
        system_prompt = system_prompt or _load_system_prompt()

        # ── 1. 提取工具 Function 对象，作为全量工具仓库 ───────────────────
        self._all_tools: dict[str, Function] = {}
        for t in tools:
            if isinstance(t, Function):
                self._all_tools[t.name] = t
            elif isinstance(t, _Toolkit):
                for fn in t.get_functions():
                    self._all_tools[fn.name] = fn

        # ── 2. 本轮 active tools 将在 _prepare_runtime 中动态选择 ──
        self._tools: dict[str, Function] = {}
        self._tool_schemas: list[dict] = []
        self._active_tool_group_names: list[str] = []
        self._capability_state = ActiveCapabilityState()

        tool_names = list(self._all_tools.keys())
        debug(f"工具仓库已加载: {len(tool_names)} 个")
        debug(f"工具仓库列表: {', '.join(sorted(tool_names))}")

        # ── 3. 初始化 LLM provider ─────────────────────────────────────
        _log_dir = Path(memory_dir).parent / "logs" if memory_dir else Path.cwd() / "data" / "logs"
        _log_dir.mkdir(parents=True, exist_ok=True)

        cfg = ProviderConfig(
            provider=provider,
            model=model,
            api_key=api_key,
            base_url=base_url,
            max_tokens=max_tokens,
            temperature=temperature,
            system_prompt=system_prompt,
            context_window=context_window,
            compact_trigger_ratio=compact_trigger_ratio,
            compact_target_ratio=compact_target_ratio,
        )
        if provider == "anthropic":
            from agent.provider.anthropic import AnthropicProvider
            self._provider = AnthropicProvider(cfg)
        else:
            self._provider = OpenAIProvider(cfg)

        self._context_compactor = ContextCompactor(
            self._provider,
            ContextCompactionConfig(
                context_window=self._provider.config.context_window,
                max_output_tokens=self._provider.config.max_tokens,
                trigger_ratio=self._provider.config.compact_trigger_ratio,
                target_ratio=self._provider.config.compact_target_ratio,
            ),
            info_log=info,
        )

        # ── 4. 消息历史（同进程内跨 run() 持久） ──────────────────────
        self._messages: list[Message] = []

        # ── 5. System Prompt 管理 ────────────────────────────────────────────
        self._base_system_prompt = system_prompt  # 原始提示词，用于 Skill 切换
        self._active_system_prompt = system_prompt

        # ── 6. 中断信号 ────────────────────────────────────────────────
        self._interrupted = threading.Event()
        self._setup_interrupt_handlers()

        # ── 7. 文本工具调用重试计数器 ────────────────────────────────────
        self._text_tool_retries = 0
        self._empty_final_retries = 0

        # ── 7. 事件回调（SSE/前端通知） ───────────────────────────────
        self._event_callback = event_callback
        self._confirm_callback = None  # 外部可设置为 callable(tc) → bool

        # ── 8. 当前工具上下文（用于 thinking 事件关联） ──────────────
        self._current_tool_call_id: str | None = None
        self._current_tool_name: str | None = None
        self._trace_recorder = None
        self._last_preparation = None
        self._lifecycle_state = RuntimeLifecycleState()
        self._active_agent_run_id: str | None = None
        self._optimization_artifact_publish_status: str | None = None
        self._repetition_guard = RuntimeRepetitionGuard()
        self._force_final_response = False

    # ── 事件发送 ──────────────────────────────────────────────────────────

    def _emit(self, event_type: str, data=None):
        """发送事件到回调（如果已注册）。

        thinking 事件自动注入当前工具上下文（tool_call_id / tool），
        使前端能将运行时日志精确路由到对应工具条目。
        """
        emit_runtime_event(
            event_type=event_type,
            data=data,
            trace_recorder=self._trace_recorder,
            event_callback=self._event_callback,
            current_tool_call_id=self._current_tool_call_id,
            current_tool_name=self._current_tool_name,
        )

    # ── 公开接口 ──────────────────────────────────────────────────────────

    def run(
        self,
        user_input_str: str,
        project_id: str = "",
        conversation_id: str = "",
        agent_run_id: str = "",
        user_message_already_in_context: bool = False,
    ) -> str:
        """执行一次 AI 对话，包含可能的多次工具调用。

        流程:
          1. 确认本轮用户消息已进入 LLM 上下文
          2. 循环调用 LLM → 工具执行 → 再调 LLM → ...
          3. 直到 LLM 纯文本回复或达到最大轮数
          4. 注入上下文压缩摘要
          5. 返回 LLM 最终回复文本

        Args:
            user_input_str: 用户输入文本
            project_id: 当前 Project ID。
            conversation_id: 当前 Conversation ID，用于隔离同一 Project 下的对话上下文。
            agent_run_id: 本次后台 AgentRun ID，用于同步案例和步骤指针。
            user_message_already_in_context: 调用方已经把本轮 user message
                保存并加载进 self._messages 时为 True，避免 Runtime 重复追加。
        """

        # 重置中断标志
        self._interrupted.clear()
        self._repetition_guard.reset()
        self._force_final_response = False
        self._active_agent_run_id = agent_run_id or None
        self._optimization_artifact_publish_status = None
        self._lifecycle_state = initialize_lifecycle_state(
            project_id,
            conversation_id,
        )
        info(
            f"[RUN_CONTEXT] project_id={project_id or 'none'} "
            f"conversation_id={conversation_id or 'none'} "
            f"agent_run_id={agent_run_id or 'none'} "
            f"simulation_case_id={self._lifecycle_state.simulation_case_id or 'none'} "
            f"workflow_step_id={self._lifecycle_state.workflow_step_id or 'none'}"
        )

        # 基于用户输入动态选择 Skill 和 tool group
        self._prepare_runtime(user_input_str)
        self._repetition_guard.remember_skills(self._active_skill_names())

        if project_id:
            self._update_runtime_context()

        # 确保本轮用户输入参与 LLM 调用。CLI/API 会先把消息保存到
        # messages.json 再加载历史，因此这里用开关避免重复追加同一条 user。
        if not user_message_already_in_context:
            self._messages.append(Message(role="user", content=user_input_str))
        # info(f"[USER_INPUT] {self._messages!r}")
        # 为本轮执行创建结构化 Trace。只记录 prompt/schema 哈希，不保存 API key。
        self._trace_recorder = start_trace(
            project_id=project_id or "default",
            conversation_id=conversation_id or "",
            agent_run_id=agent_run_id or "",
            user_input=user_input_str,
            provider_config=self._provider.config,
            system_prompt=self._provider.config.system_prompt,
            tool_schemas=self._tool_schemas,
            emit=self._emit,
        )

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

        closure = self._finalize_optimization_lifecycle()
        if closure and closure.get("lifecycle_status") == "blocked":
            content = (
                f"{content}\n\n"
                f"系统生命周期检查：当前优化步骤未闭环，"
                f"{closure.get('status_reason', '需要继续处理。')}"
            )

        elapsed = _time.time() - _t0
        debug(f"Agent.run() 耗时 {elapsed:.1f}s")

        return finalize_run(
            content=content,
            trace_recorder=self._trace_recorder,
            emit=self._emit,
            ai_response=ai_response,
            debug_log=debug,
        )

    def _prepare_runtime(self, user_input_str: str) -> None:
        """意图分类 + Skill加载 + 工具选择。"""
        previous_tool_names = set(self._tools)
        preparation = prepare_runtime_for_input(
            provider=self._provider,
            user_input_str=user_input_str,
            base_system_prompt=self._base_system_prompt,
            all_tools=self._all_tools,
            routing_context=self._build_routing_context(),
        )

        self._tools = preparation.active_tools
        self._tool_schemas = preparation.tool_schemas
        self._active_tool_group_names = preparation.tool_group_names
        self._capability_state = ActiveCapabilityState(
            stage_skill_names=list(preparation.loaded_skill_names),
        )

        self._active_system_prompt = preparation.system_prompt
        managed_context = self._build_managed_runtime_context()
        if managed_context:
            self._active_system_prompt = (
                f"{self._active_system_prompt}\n\n{managed_context}"
            )
        self._provider.config.system_prompt = self._active_system_prompt

        current_tool_names = set(self._tools)
        added_tool_count = len(current_tool_names - previous_tool_names)
        removed_tool_count = len(previous_tool_names - current_tool_names)
        info(
            "[CAPABILITY] action=loaded source=intent_classifier "
            f"skills={json.dumps(preparation.loaded_skill_names, ensure_ascii=False)} "
            f"tool_groups={json.dumps(self._active_tool_group_names, ensure_ascii=False)}"
        )
        info(
            "[CAPABILITY] action=toolset_updated "
            f"added={added_tool_count} removed={removed_tool_count} "
            f"baseline={len(preparation.baseline_tool_names)} total={len(self._tools)}"
        )

        debug(
            "RuntimePreparation: "
            f"intent={preparation.intent_data['intent']} "
            f"skills={preparation.intent_data.get('skills_to_load', [])} "
            f"groups={self._active_tool_group_names} "
            f"baseline={preparation.baseline_tool_names} "
            f"tools={len(self._tools)}"
        )
        self._emit("runtime_prepared", {
            "intent": preparation.intent_data["intent"],
            "tool_group_names": self._active_tool_group_names,
            "skills_to_load": preparation.intent_data.get("skills_to_load", []),
            "baseline_tool_names": preparation.baseline_tool_names,
        })

        self._last_preparation = {
            **preparation.intent_data,
            "loaded_skill_names": preparation.loaded_skill_names,
        }

    def _build_routing_context(self) -> str:
        """读取当前活动步骤，为含糊的后续指令提供最小分类上下文。"""
        state = self._lifecycle_state
        if not (
            state.project_id
            and state.conversation_id
            and state.simulation_case_id
        ):
            return ""
        try:
            from app.common.simulation_case import SimulationCaseManager
            from app.common.workflow_step import WorkflowStepManager

            simulation_case = SimulationCaseManager.get_simulation_case(
                state.project_id,
                state.conversation_id,
                state.simulation_case_id,
            )
            step_id = (
                simulation_case.active_workflow_step_id
                if simulation_case is not None
                and simulation_case.active_workflow_step_id
                else state.workflow_step_id
            )
            if not step_id:
                return ""
            step = WorkflowStepManager.get_workflow_step(
                state.project_id,
                state.conversation_id,
                state.simulation_case_id,
                step_id,
            )
            if step is None:
                return ""
            skill_names = step.skill_refs or [step.title]
            return (
                f"simulation_case_id={state.simulation_case_id}\n"
                f"active_workflow_step={step.title}\n"
                f"workflow_step_status={step.lifecycle_status}\n"
                f"workflow_step_skills={json.dumps(skill_names, ensure_ascii=False)}"
            )
        except Exception as exc:
            debug(f"意图分类生命周期上下文读取跳过: {exc}")
            return ""

    def _remember_ids_from_mapping(self, data: dict | None) -> None:
        """从 tool input/result 中记录当前生命周期指针。"""
        previous_case_id = self._lifecycle_state.simulation_case_id
        previous_step_id = self._lifecycle_state.workflow_step_id
        remember_lifecycle_ids(self._lifecycle_state, data)
        for warning in sanitize_lifecycle_state(
            self._lifecycle_state,
            previous_simulation_case_id=previous_case_id,
            previous_workflow_step_id=previous_step_id,
        ):
            info(
                "[RUN_CONTEXT] action=scope_rejected "
                f"reason={json.dumps(warning, ensure_ascii=False)}"
            )
        if (
            previous_case_id != self._lifecycle_state.simulation_case_id
            or previous_step_id != self._lifecycle_state.workflow_step_id
        ):
            info(
                "[RUN_CONTEXT] action=scope_updated "
                f"simulation_case_id={self._lifecycle_state.simulation_case_id or 'none'} "
                f"workflow_step_id={self._lifecycle_state.workflow_step_id or 'none'}"
            )

    def _update_runtime_context(self) -> None:
        """把 Runtime 当前指针写入新的 RuntimeContext 快照。"""
        try:
            persist_lifecycle_state(
                self._lifecycle_state,
                active_skill_names=self._active_skill_names(),
                active_tool_groups=self._active_tool_group_names,
            )
        except Exception as exc:
            debug(f"RuntimeContext 更新跳过: {exc}")
        self._update_agent_run_lifecycle_scope()

    def _update_agent_run_lifecycle_scope(self) -> None:
        """把 Runtime 新发现的案例和步骤同步到当前 AgentRun 及其 Trace。"""
        state = self._lifecycle_state
        if not (
            self._active_agent_run_id
            and state.project_id
            and state.conversation_id
        ):
            return

        updates = {
            "simulation_case_id": state.simulation_case_id,
            "workflow_step_id": state.workflow_step_id,
        }
        try:
            from app.common.agent_run import AgentRunManager
            from app.common.trace import TraceManager

            AgentRunManager.update_agent_run(
                state.project_id,
                state.conversation_id,
                self._active_agent_run_id,
                updates,
            )
            TraceManager.update_trace(
                state.project_id,
                state.conversation_id,
                self._active_agent_run_id,
                updates,
            )
        except Exception as exc:
            debug(f"AgentRun 生命周期范围更新跳过: {exc}")

    def _active_skill_names(self) -> list[str]:
        """返回当前 AgentRun 中实际激活的全部 Skill 名称。"""
        return self._capability_state.all_skill_names()

    # ── 手动工具调用循环 ──────────────────────────────────────────────────

    def _run_loop(self) -> str:
        """编排 LLM ↔ 工具执行循环，直到得到最终文本或终止状态。

        这个函数只负责“流程控制”，具体动作下沉到 helper：
        - call_llm_round(): 调用一轮 LLM。
        - _handle_final_response(): 处理没有 tool_calls 的最终文本。
        - _handle_tool_calls(): 执行本轮所有工具调用。

        事件边界：
        - 最终回复不在这里发送 response/final 事件；只返回文本给 run()。
        - run() 统一负责发送 final 事件、trace finalize、经验提炼。
        - thinking 只用于工具执行过程中的中间文本或纠正提示。
        """
        # reasoning_content 只展示第一次，避免多轮工具循环中重复刷屏。
        # 它不是最终回答，只是 provider 可能返回的推理辅助文本。
        display_reasoning = True

        # 工具选择阶段使用较低 temperature，减少工具调用抖动。
        # 最终二次润色目前处于调试禁用状态，不在 _run_loop 中重新调用 LLM。
        LOOP_TEMPERATURE = 0.1

        # 如果上一轮因为中断等原因留下了 assistant tool_calls，
        # 但没有对应的 tool message，下一次 API 调用可能被拒绝。
        # 这里先补齐 skipped tool message，保证消息历史满足 function calling 协议。
        cleanup_orphan_tool_calls(self._messages, debug_log=debug)

        # 文本形式假工具调用的纠正次数按一次 run_loop 独立计算。
        # 例如模型写出 [run_wrf(...)]，而不是实际发 function calling。
        self._text_tool_retries = 0
        self._empty_final_retries = 0

        # 每一次循环代表一次“问 LLM 下一步做什么”：
        # - LLM 可能直接给最终文本；
        # - 也可能返回一个或多个 tool_calls；
        # - 工具结果写回 messages 后，再进入下一轮继续问 LLM。
        for _round in range(1, MAX_TOOL_ROUNDS + 1):
            # 调用一轮 LLM。helper 会处理日志、llm_start 事件和 API 异常。
            # 返回值有三种：
            # - Response：正常 LLM 回复；
            # - None：本轮超时但允许继续重试；
            # - str：不可恢复错误或终止文本，需要直接结束 run_loop。
            response = call_llm_round(
                provider=self._provider,
                messages=self._messages,
                tool_schemas=(
                    [] if self._force_final_response else self._tool_schemas
                ),
                temperature=LOOP_TEMPERATURE,
                round_index=_round,
                max_tool_rounds=MAX_TOOL_ROUNDS,
                emit=self._emit,
                info_log=info,
                warn_log=warn,
                error_log=error,
                start_spinner=start_spinner,
                context_compactor=self._context_compactor,
                runtime_context=lifecycle_state_to_dict(
                    self._lifecycle_state,
                    active_skill_names=self._active_skill_names(),
                    active_tool_groups=self._active_tool_group_names,
                ),
                project_id=self._lifecycle_state.project_id or "",
                conversation_id=self._lifecycle_state.conversation_id or "",
                agent_run_id=self._active_agent_run_id or "",
            )

            # None 只表示“本轮没有拿到可用回复，但还没有终止”，
            # 典型场景是 API timeout 且未达到最大轮数。
            if response is None:
                continue

            # 字符串表示 helper 已经把异常转换为用户可见的终止文本，
            # 比如“API 连接错误”或“API 超时，已终止”。
            if isinstance(response, str):
                return response

            # 如果 provider 返回 reasoning_content，只发第一次 reasoning 事件。
            # display_reasoning 会被 helper 更新为 False。
            display_reasoning = self._emit_reasoning_once(response, display_reasoning)

            # 无论后面是最终回复还是工具调用，都先把 assistant 原始回复写入历史。
            # 如果最终回复后续被清理过，_handle_final_response 会替换最后一条 assistant。
            # 如果包含 tool_calls，这条 assistant message 必须保留，后续 tool message 才能匹配。
            append_assistant_response(self._messages, response)

            # 没有 tool_calls，说明 LLM 认为当前任务已经可以用纯文本结束。
            # 这条路径只返回最终文本，不发 response/final 事件。
            if not response.tool_calls:
                final_content = self._handle_final_response(response)

                # None 表示发现了“文本形式假工具调用”，并已经向 messages 注入纠正提示。
                # 此时不能结束，需要继续下一轮，让 LLM 改用真正的 function calling。
                if final_content is None:
                    continue

                # 正常最终回复。外层 run() 会负责最终展示、final 事件和 trace 收尾。
                return final_content

            # 有 tool_calls 时，response.content 不是最终答案，而是工具过程中的说明文字。
            # 这时才把它发成 thinking，进入前端的过程日志 toolContent。
            # 如果没有 tool_calls，则不会在这里发 thinking，避免最终答案重复显示。
            if response.content:
                self._emit("thinking", {"text": strip_dsl_markup(response.content)})

            # 执行本轮所有工具调用，并把每个工具结果作为 tool message 写回 messages。
            # 如果执行过程中发生用户中断，helper 会返回终止文本；否则返回 None。
            tool_result = self._handle_tool_calls(response.tool_calls)
            if tool_result is not None:
                return tool_result

            # 工具执行完成后再检查一次中断标志。
            # 有些中断可能发生在工具内部或工具之间，兜底在这里终止循环。
            if self._interrupted.is_set():
                return "【用户中断】"

            # 工具结果已经写回 messages，本轮即将结束。
            # 如果存在 active plan，就追加一条系统进度提示，帮助下一轮 LLM 继续推进。
            self._append_runtime_progress_hint()

            # 进入下一轮：让 LLM 阅读刚刚的工具结果和进度提示，
            # 决定继续调用工具，还是生成最终文本。
            continue

        # 兜底保护：如果 LLM 一直调用工具或一直重试，超过最大轮数后强制终止。
        warn(f"达到最大工具调用轮数限制 ({MAX_TOOL_ROUNDS})")
        return "【达到最大轮数限制，自动终止】"

    def _emit_reasoning_once(self, response: Response, display_reasoning: bool) -> bool:
        """只发送第一段 reasoning_content。"""
        return emit_reasoning_once(
            emit=self._emit,
            response=response,
            display_reasoning=display_reasoning,
        )

    def _handle_final_response(self, response: Response) -> str | None:
        """处理无工具调用时的最终文本。返回 None 表示已注入纠正提示，需要重试。"""
        (
            final_content,
            self._text_tool_retries,
            self._empty_final_retries,
        ) = handle_final_response(
            response=response,
            messages=self._messages,
            text_tool_retries=self._text_tool_retries,
            empty_final_retries=self._empty_final_retries,
            emit=self._emit,
            warn_log=warn,
            debug_log=debug,
        )
        return final_content

    def _handle_tool_calls(self, tool_calls: list[ToolCall]) -> str | None:
        """使用工具快照执行本轮调用，并在批次末应用 Skill 切换。"""
        self._repetition_guard.begin_tool_round(len(tool_calls))
        tools_snapshot = dict(self._tools)
        pending_transition: CapabilityTransition | None = None
        pending_recovery_reason: str | None = None
        self._pending_recovery_reason = None
        for index, tc in enumerate(tool_calls):
            if tc.name == "load_skill" and not self._interrupted.is_set():
                base_state = (
                    pending_transition.state
                    if pending_transition is not None
                    else self._capability_state
                )
                base_tools = (
                    pending_transition.active_tools
                    if pending_transition is not None
                    else self._tools
                )
                transition = self._handle_skill_load_call(
                    tc,
                    current_state=base_state,
                    current_tools=base_tools,
                )
                if transition is not None:
                    pending_transition = transition
                continue

            result = self._handle_tool_call(
                tool_calls,
                index,
                tc,
                tools_snapshot=tools_snapshot,
            )
            if result is not None:
                return result
            if self._pending_recovery_reason:
                pending_recovery_reason = self._pending_recovery_reason

        if pending_recovery_reason:
            base_state = (
                pending_transition.state
                if pending_transition is not None
                else self._capability_state
            )
            base_tools = (
                pending_transition.active_tools
                if pending_transition is not None
                else self._tools
            )
            try:
                pending_transition = build_capability_transition(
                    skill_names_json='["recovery-management"]',
                    mode="append",
                    reason=pending_recovery_reason,
                    current_state=base_state,
                    current_tools=base_tools,
                    all_tools=self._all_tools,
                )
            except Exception as exc:
                warn(f"无法自动加载 recovery-management: {exc}")
        if pending_transition is not None:
            self._apply_capability_transition(pending_transition)
        convergence_action = self._repetition_guard.finish_tool_round()
        if convergence_action == "warn":
            self._messages.append(Message(
                role="system",
                content=(
                    "【收束提醒】本轮所有工具调用都在重复请求当前上下文中"
                    "已经存在的 Skill 或文件片段。请停止重复读取，直接使用"
                    "已有证据回答用户；只有提出不同且必要的操作时才继续调用工具。"
                ),
            ))
            info("[RUNTIME_GUARD] action=convergence_warning reason=duplicate_context")
        elif convergence_action == "force_final":
            self._force_final_response = True
            self._messages.append(Message(
                role="system",
                content=(
                    "【强制收束】你已经连续两轮只请求重复上下文。下一轮工具"
                    "暂时不可用。请立即根据已有消息、工具结果和生命周期状态"
                    "生成面向用户的最终回复，不要描述内部限制。"
                ),
            ))
            info("[RUNTIME_GUARD] action=force_final reason=duplicate_context")
        return None

    def _handle_tool_call(
        self,
        tool_calls: list[ToolCall],
        index: int,
        tc: ToolCall,
        *,
        tools_snapshot: dict[str, Function] | None = None,
    ) -> str | None:
        """执行单个工具调用，并把结果写回消息历史。"""
        if self._interrupted.is_set():
            self._emit("interrupted")
            info("用户中断了操作")
            self._messages.append(make_tool_message(tc, "用户中断了操作"))
            for remaining in tool_calls[index + 1:]:
                self._messages.append(make_tool_message(
                    remaining,
                    json.dumps({"status": "skipped", "reason": "用户中断了操作"}),
                ))
            return "【用户中断】"

        if tc.name in EXPENSIVE_TOOLS and not self._confirm_tool(tc):
            self._emit("tool_skip", {"tool": tc.name, "reason": "用户取消"})
            info(f"用户取消了: {tc.name}")
            self._messages.append(make_tool_message(tc, "用户取消了此操作"))
            return None

        fn = (tools_snapshot or self._tools).get(tc.name)
        if fn is None:
            self._emit("tool_error", {"tool": tc.name, "error": "未知工具"})
            warn(f"LLM 调用了未知工具: {tc.name}")
            self._messages.append(make_tool_message(
                tc,
                json.dumps({"status": "error", "error": f"未知工具: {tc.name}"}),
            ))
            return None

        duplicate_read_result = self._repetition_guard.duplicate_read_result(
            tc.name,
            tc.input,
        )
        if duplicate_read_result is not None:
            self._repetition_guard.observe_tool_call(duplicate_context=True)
            emit_tool_start(
                tc=tc,
                emit=self._emit,
                trace_recorder=self._trace_recorder,
                debug_log=debug,
            )
            self._messages.append(make_tool_message(tc, duplicate_read_result))
            emit_tool_end(
                tc=tc,
                result_str=duplicate_read_result,
                emit=self._emit,
                trace_recorder=self._trace_recorder,
                debug_log=debug,
            )
            info(
                "[CAPABILITY] action=duplicate_read_skipped "
                f"path={json.dumps(tc.input.get('path', ''), ensure_ascii=False)}"
            )
            return None

        self._repetition_guard.observe_tool_call(duplicate_context=False)

        self._inject_lifecycle_tool_args(tc, fn)
        managed_error = self._validate_managed_tool_call(tc)
        if managed_error:
            self._emit(
                "tool_error",
                {"tool": tc.name, "error": managed_error},
            )
            warn(managed_error)
            self._messages.append(
                make_tool_message(
                    tc,
                    json.dumps(
                        {"status": "rejected", "error": managed_error},
                        ensure_ascii=False,
                    ),
                )
            )
            return None

        emit_tool_start(
            tc=tc,
            emit=self._emit,
            trace_recorder=self._trace_recorder,
            debug_log=debug,
        )
        result_str = execute_tool_function(
            tc=tc,
            fn=fn,
            emit=self._emit,
            set_emit=_set_emit,
            set_tool_context=self._set_tool_context,
            error_log=error,
        )
        self._repetition_guard.remember_read_result(
            tc.name,
            tc.input,
            result_str,
        )
        result_str = postprocess_tool_result(
            tool_name=tc.name,
            result_str=result_str,
            tool_input=tc.input,
            debug_log=debug,
        )
        self._remember_optimization_publish_status(tc, result_str)
        self._pending_recovery_reason = block_active_workflow_step_for_tool_error(
            self._lifecycle_state,
            tool_name=tc.name,
            result_str=result_str,
        )
        self._remember_tool_context_ids(tc, result_str)
        self._messages.append(make_tool_message(tc, result_str))
        emit_tool_end(
            tc=tc,
            result_str=result_str,
            emit=self._emit,
            trace_recorder=self._trace_recorder,
            debug_log=debug,
        )
        self._update_runtime_context()
        return None

    def _handle_skill_load_call(
        self,
        tc: ToolCall,
        *,
        current_state: ActiveCapabilityState,
        current_tools: dict[str, Function],
    ) -> CapabilityTransition | None:
        """校验 load_skill 请求，并把完整 Skill 正文写入 tool Message。"""
        emit_tool_start(
            tc=tc,
            emit=self._emit,
            trace_recorder=self._trace_recorder,
            debug_log=debug,
        )
        try:
            transition = build_capability_transition(
                skill_names_json=str(tc.input.get("skill_names_json", "")),
                mode=str(tc.input.get("mode", "stage")),
                reason=str(tc.input.get("reason", "")),
                current_state=current_state,
                current_tools=current_tools,
                all_tools=self._all_tools,
            )
            requested_names = [
                doc.name for doc in transition.requested_documents
            ]
            already_delivered = self._repetition_guard.repeated_skill_names(
                requested_names
            )
            transition_is_noop = (
                transition.state.all_skill_names()
                == current_state.all_skill_names()
                and not transition.added_tool_names
                and not transition.removed_tool_names
            )
            self._repetition_guard.observe_tool_call(
                duplicate_context=(
                    bool(requested_names)
                    and len(already_delivered) == len(requested_names)
                    and transition_is_noop
                )
            )
            result_str = transition.result_json(already_delivered)
            self._repetition_guard.remember_skills(requested_names)
            info(
                "[CAPABILITY] action=skill_read source=load_skill "
                f"skills={json.dumps(requested_names, ensure_ascii=False)} "
                f"already_available={json.dumps(sorted(already_delivered), ensure_ascii=False)} "
                f"mode={transition.mode} status=success"
            )
        except Exception as exc:
            self._repetition_guard.observe_tool_call(duplicate_context=False)
            transition = None
            result_str = json.dumps(
                {
                    "status": "error",
                    "error": str(exc),
                    "error_type": exc.__class__.__name__,
                },
                ensure_ascii=False,
            )
            info(
                "[CAPABILITY] action=skill_read source=load_skill "
                f"status=failed reason={json.dumps(str(exc), ensure_ascii=False)}"
            )

        self._messages.append(make_tool_message(tc, result_str))
        emit_tool_end(
            tc=tc,
            result_str=result_str,
            emit=self._emit,
            trace_recorder=self._trace_recorder,
            debug_log=debug,
        )
        return transition

    def _apply_capability_transition(
        self,
        transition: CapabilityTransition,
    ) -> None:
        """在 tool-call 批次末原子应用已校验的 Skill 与工具集合。"""
        previous_skill_names = self._active_skill_names()
        self._capability_state = transition.state
        self._active_tool_group_names = list(transition.tool_group_names)
        self._tools = transition.active_tools
        self._tool_schemas = transition.tool_schemas
        skill_context = SkillLoader.build_prompt_context(
            transition.active_documents,
            title="Loaded Runtime Skills",
        )
        self._active_system_prompt = "\n\n".join(
            part for part in (self._base_system_prompt, skill_context) if part
        )
        managed_context = self._build_managed_runtime_context()
        if managed_context:
            self._active_system_prompt = (
                f"{self._active_system_prompt}\n\n{managed_context}"
            )
        self._provider.config.system_prompt = self._active_system_prompt

        if isinstance(self._last_preparation, dict):
            self._last_preparation["loaded_skill_names"] = self._active_skill_names()

        payload = {
            "mode": transition.mode,
            "reason": transition.reason,
            "previous_skill_names": previous_skill_names,
            "active_skill_names": self._active_skill_names(),
            "active_tool_groups": self._active_tool_group_names,
            "added_tool_names": transition.added_tool_names,
            "removed_tool_names": transition.removed_tool_names,
            "tool_count": len(self._tools),
        }
        info(
            "[CAPABILITY] action=skill_transition source=load_skill "
            f"mode={transition.mode} "
            f"skills={json.dumps(self._active_skill_names(), ensure_ascii=False)} "
            f"tool_groups={json.dumps(self._active_tool_group_names, ensure_ascii=False)}"
        )
        info(
            "[CAPABILITY] action=toolset_updated source=load_skill "
            f"added={len(transition.added_tool_names)} "
            f"removed={len(transition.removed_tool_names)} total={len(self._tools)}"
        )
        self._emit("capability_updated", payload)
        if self._trace_recorder is not None:
            try:
                self._trace_recorder.record_skill_transition(payload)
            except Exception as exc:
                debug(f"Skill transition Trace 写入跳过: {exc}")
        self._align_workflow_step_with_stage_skill(
            preferred_skill_names=[
                doc.name
                for doc in transition.requested_documents
                if doc.name != "lifecycle-management"
            ]
        )
        self._update_runtime_context()

    def _align_workflow_step_with_stage_skill(
        self,
        preferred_skill_names: list[str] | None = None,
    ) -> None:
        """动态加载阶段 Skill 后，将 Runtime 指针切到同名 WorkflowStep。"""
        state = self._lifecycle_state
        if not (
            state.project_id
            and state.conversation_id
            and state.simulation_case_id
        ):
            return
        active_skill_names = set(self._active_skill_names())
        try:
            from app.common.simulation_case import SimulationCaseManager
            from app.common.workflow_step import WorkflowStepManager

            steps = WorkflowStepManager.list_workflow_steps(
                state.project_id,
                state.conversation_id,
                state.simulation_case_id,
            )
            candidate_statuses = {"pending", "blocked", "running"}

            def _matches(step, skill_names: set[str]) -> bool:
                return step.title in skill_names or any(
                    skill_ref in skill_names
                    for skill_ref in step.skill_refs
                )

            preferred = set(preferred_skill_names or [])
            target = None
            if preferred:
                target = next(
                    (
                        step
                        for step in steps
                        if _matches(step, preferred)
                        and step.lifecycle_status in candidate_statuses
                    ),
                    None,
                )
            if target is None:
                target = next(
                    (
                        step
                        for step in steps
                        if _matches(step, active_skill_names)
                        and step.lifecycle_status in candidate_statuses
                    ),
                    None,
                )
            if target is None:
                return

            unsatisfied_dependencies = _unsatisfied_workflow_step_dependencies(
                target,
                steps,
            )
            if unsatisfied_dependencies:
                info(
                    "[RUN_CONTEXT] action=stage_alignment_skipped "
                    f"skill={json.dumps(target.title, ensure_ascii=False)} "
                    "reason=dependencies_incomplete "
                    f"dependencies={json.dumps(unsatisfied_dependencies, ensure_ascii=False)}"
                )
                return

            simulation_case = SimulationCaseManager.get_simulation_case(
                state.project_id,
                state.conversation_id,
                state.simulation_case_id,
            )
            steps_by_id = {
                step.workflow_step_id: step
                for step in steps
            }
            active_step = (
                steps_by_id.get(simulation_case.active_workflow_step_id)
                if simulation_case is not None
                else None
            )
            if (
                active_step is not None
                and active_step.workflow_step_id != target.workflow_step_id
                and active_step.lifecycle_status in {"running", "blocked"}
            ):
                info(
                    "[RUN_CONTEXT] action=stage_alignment_skipped "
                    f"skill={json.dumps(target.title, ensure_ascii=False)} "
                    f"reason=active_step_{active_step.lifecycle_status} "
                    f"active_workflow_step_id={active_step.workflow_step_id}"
                )
                return

            previous_step_id = state.workflow_step_id
            state.workflow_step_id = target.workflow_step_id
            if (
                simulation_case is not None
                and simulation_case.active_workflow_step_id != target.workflow_step_id
            ):
                SimulationCaseManager.update_simulation_case(
                    state.project_id,
                    state.conversation_id,
                    state.simulation_case_id,
                    {
                        "active_workflow_step_id": target.workflow_step_id,
                    },
                )
            if previous_step_id != state.workflow_step_id:
                info(
                    "[RUN_CONTEXT] action=stage_aligned "
                    f"workflow_step_id={state.workflow_step_id} "
                    f"skill={json.dumps(target.title, ensure_ascii=False)} "
                    f"status={target.lifecycle_status}"
                )
        except Exception as exc:
            debug(f"WorkflowStep 阶段对齐跳过: {exc}")

    def _inject_lifecycle_tool_args(self, tc: ToolCall, fn: Function) -> None:
        """向支持生命周期参数的工具注入当前范围，避免 LLM 编造基础 ID。"""
        try:
            parameter_names = set(inspect.signature(fn.entrypoint).parameters)
        except (TypeError, ValueError):
            return

        scope_values = {
            "project_id": self._lifecycle_state.project_id,
            "conversation_id": self._lifecycle_state.conversation_id,
            "simulation_case_id": self._lifecycle_state.simulation_case_id,
            "workflow_step_id": self._lifecycle_state.workflow_step_id,
            "agent_run_id": getattr(self, "_active_agent_run_id", None),
        }
        if "optimization_workdir" in parameter_names:
            scope_values["optimization_workdir"] = self._optimization_workdir()
        scope_exclusions = {
            "create_simulation_case": {
                "simulation_case_id",
                "workflow_step_id",
            },
            "set_runtime_context": {
                "workflow_step_id",
            },
        }
        for field_name, field_value in scope_values.items():
            if field_name not in parameter_names or not field_value:
                continue
            if field_name in scope_exclusions.get(tc.name, set()):
                continue
            if field_name in {
                "project_id",
                "conversation_id",
                "agent_run_id",
                "optimization_workdir",
            }:
                tc.input[field_name] = field_value
            else:
                current_value = normalize_lifecycle_id(tc.input.get(field_name))
                if not current_value:
                    tc.input[field_name] = field_value

    def _optimization_workdir(self) -> str | None:
        """Return the Runtime-owned optimization directory for this AgentRun."""
        state = self._lifecycle_state
        if (
            "simulation-optimization" not in self._active_skill_names()
            or not state.project_id
            or not state.conversation_id
            or not state.simulation_case_id
            or not self._active_agent_run_id
        ):
            return None
        run_path_id = self._active_agent_run_id.rsplit("_", 1)[-1]
        path = (
            StateManager.projects_root()
            / state.project_id
            / "conversations"
            / state.conversation_id
            / "simulation_cases"
            / state.simulation_case_id
            / "work"
            / run_path_id
            / "opt"
        )
        path.mkdir(parents=True, exist_ok=True)
        try:
            return path.relative_to(Path(__file__).resolve().parent.parent).as_posix()
        except ValueError:
            return str(path)

    def _build_managed_runtime_context(self) -> str:
        """Expose immutable Runtime paths required by specialized Skills."""
        parts: list[str] = []
        try:
            snapshot = build_runtime_context_snapshot(
                self._lifecycle_state,
                active_skill_names=self._active_skill_names(),
                active_tool_groups=self._active_tool_group_names,
            )
            config_guard = snapshot.get("config_generation_guard")
            if config_guard:
                info(
                    "[RUN_CONTEXT] action=config_generation_guard "
                    f"kind={config_guard.get('kind')} "
                    f"next={json.dumps(config_guard.get('required_next_action'), ensure_ascii=False)}"
                )
                parts.append(
                    "[ConfigGenerationGuard]\n"
                    + json.dumps(config_guard, ensure_ascii=False, default=str)
                )
        except Exception as exc:
            debug(f"ConfigGenerationGuard 构建跳过: {exc}")

        workdir = self._optimization_workdir()
        if workdir:
            info(
                "[RUN_CONTEXT] action=managed_path "
                f"optimization_workdir={json.dumps(workdir, ensure_ascii=False)}"
            )
            parts.append(
                "[ManagedRuntimePaths]\n"
                f"agent_run_id={self._active_agent_run_id}\n"
                f"optimization_workdir={workdir}\n"
                "The optimization_workdir above is created and owned by Runtime. "
                "Use it exactly; do not derive, rename, or replace its agent_run_id. "
                "The execute_python tool receives it as a Path variable named "
                "optimization_workdir."
            )
        return "\n\n".join(parts)

    def _validate_managed_tool_call(self, tc: ToolCall) -> str | None:
        """Reject optimization Python code that targets another work directory."""
        expected = self._optimization_workdir()
        if not expected:
            return None
        if (
            tc.name == "update_workflow_step_status"
            and tc.input.get("lifecycle_status") == "completed"
        ):
            assessment = assess_optimization_closure(
                expected,
                self._optimization_artifact_publish_status,
                project_id=self._lifecycle_state.project_id,
                conversation_id=self._lifecycle_state.conversation_id,
                simulation_case_id=self._lifecycle_state.simulation_case_id,
                workflow_step_id=self._lifecycle_state.workflow_step_id,
            )
            if assessment["lifecycle_status"] != "completed":
                return (
                    "Optimization WorkflowStep cannot be completed: "
                    f"{assessment['status_reason']}"
                )
        if (
            tc.name == "publish_artifact"
            and tc.input.get("artifact_type") == "optimization_bundle"
        ):
            publication_error = optimization_publication_error(
                expected,
                project_id=self._lifecycle_state.project_id,
                conversation_id=self._lifecycle_state.conversation_id,
                simulation_case_id=self._lifecycle_state.simulation_case_id,
                workflow_step_id=self._lifecycle_state.workflow_step_id,
            )
            if publication_error:
                return publication_error
        if tc.name != "execute_python":
            return None
        code = tc.input.get("code")
        if not isinstance(code, str):
            return None
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return None
        expected_segment = self._active_agent_run_id or ""
        for node in ast.walk(tree):
            if not isinstance(node, ast.Constant) or not isinstance(
                node.value,
                str,
            ):
                continue
            normalized = node.value.replace("\\", "/")
            marker = "/work/"
            if normalized.startswith("work/"):
                suffix = normalized[len("work/"):]
            elif marker in normalized:
                suffix = normalized.split(marker, 1)[1]
            else:
                continue
            first_segment = suffix.split("/", 1)[0]
            if first_segment and first_segment != expected_segment:
                return (
                    "Runtime rejected an optimization write outside the "
                    f"managed AgentRun directory. Required work directory: "
                    f"{expected}; found work/{first_segment}. Use the injected "
                    "optimization_workdir variable."
                )
        return None

    def _remember_optimization_publish_status(
        self,
        tc: ToolCall,
        result_str: str,
    ) -> None:
        """Remember whether this run published its optimization bundle."""
        if (
            tc.name != "publish_artifact"
            or tc.input.get("artifact_type") != "optimization_bundle"
        ):
            return
        try:
            payload = json.loads(result_str)
        except (TypeError, json.JSONDecodeError):
            self._optimization_artifact_publish_status = "failed"
            return
        if payload.get("status") == "succeeded":
            self._optimization_artifact_publish_status = "succeeded"
        elif self._optimization_artifact_publish_status != "succeeded":
            self._optimization_artifact_publish_status = "failed"

    def _finalize_optimization_lifecycle(self) -> dict | None:
        """Synchronize the active optimization step from gates and Artifact."""
        workdir = self._optimization_workdir()
        state = self._lifecycle_state
        if not (
            workdir
            and state.project_id
            and state.conversation_id
            and state.simulation_case_id
            and state.workflow_step_id
        ):
            return None
        try:
            result = finalize_optimization_workflow(
                project_id=state.project_id,
                conversation_id=state.conversation_id,
                simulation_case_id=state.simulation_case_id,
                workflow_step_id=state.workflow_step_id,
                workdir=workdir,
                artifact_publish_status=(
                    self._optimization_artifact_publish_status
                ),
            )
            info(
                "[LIFECYCLE] entity=WorkflowStep "
                f"id={state.workflow_step_id} action=optimization_closure "
                f"status={result.get('lifecycle_status')} "
                f"reason={json.dumps(result.get('status_reason'), ensure_ascii=False)}"
            )
            return result
        except Exception as exc:
            warn(f"优化生命周期自动收尾失败: {exc}")
            return {
                "lifecycle_status": "blocked",
                "status_reason": f"优化生命周期自动收尾失败：{exc}",
                "updated": False,
            }

    def _set_tool_context(self, tool_call_id: str | None, tool_name: str | None) -> None:
        """设置当前工具上下文，用于 thinking 事件关联工具。"""
        self._current_tool_call_id = tool_call_id
        self._current_tool_name = tool_name

    def _remember_tool_context_ids(self, tc: ToolCall, result_str: str) -> None:
        """从工具输入和输出中记录新的生命周期 ID。"""
        self._remember_ids_from_mapping(tc.input)
        try:
            result_for_ids = json.loads(result_str)
            if isinstance(result_for_ids, dict):
                self._remember_ids_from_mapping(result_for_ids)
        except Exception:
            pass

    def _append_runtime_progress_hint(self) -> None:
        """工具轮次结束后，刷新一条 RuntimeContext 快照给下一轮 LLM。"""
        snapshot = build_runtime_context_snapshot(
            self._lifecycle_state,
            active_skill_names=self._active_skill_names(),
            active_tool_groups=self._active_tool_group_names,
        )
        if not snapshot:
            return
        self._messages[:] = [
            message
            for message in self._messages
            if not (
                message.role == "user"
                and isinstance(message.content, str)
                and (
                    message.content.startswith(RUNTIME_CONTEXT_MARKER)
                    or message.content.startswith("[RuntimeContext]")
                )
            )
        ]
        self._messages.append(Message(
            role="user",
            content=(
                f"{RUNTIME_CONTEXT_MARKER}\n"
                + json.dumps(snapshot, ensure_ascii=False, default=str)
            ),
        ))
        self._emit("runtime_context_update", {"snapshot": snapshot})

    # ── 昂贵操作确认 ──────────────────────────────────────────────────────

    def _confirm_tool(self, tc: ToolCall) -> bool:
        """提示用户确认是否执行此工具。"""
        return confirm_tool(
            tc=tc,
            confirm_callback=self._confirm_callback,
            start_spinner=start_spinner,
            stop_spinner=stop_spinner,
        )

    # ── 中断处理 ──────────────────────────────────────────────────────────

    def _setup_interrupt_handlers(self):
        """注册中断信号处理器。"""
        setup_interrupt_handlers(self._interrupted)

    def interrupt(self):
        """供外部调用的中断方法。"""
        self._interrupted.set()

    @property
    def is_interrupted(self) -> bool:
        return self._interrupted.is_set()
