"""ContextReader — 第 2 层：轻量上下文修正。

结合 current_stage、active_case、last_tool_result 等上下文，
对规则匹配结果进行修正或覆盖。
不调用 LLM。
"""

from __future__ import annotations

from app.capabilities.task_routing.models import IntentResult, RouterInput


class ContextReader:
    """上下文读取与意图补全。"""

    def refine(
        self, candidate: IntentResult, router_input: RouterInput
    ) -> IntentResult:
        """基于上下文修正候选结果。"""
        result = self._check_last_tool_result(router_input)
        if result is not None:
            return result

        result = self._check_active_case_and_continue(router_input)
        if result is not None:
            return result

        return candidate

    @staticmethod
    def _check_last_tool_result(
        router_input: RouterInput,
    ) -> IntentResult | None:
        """last_tool_result 包含失败信息 + 用户请求诊断 → 修正到对应的 diagnosis。"""
        if not router_input.last_tool_result or not router_input.user_message:
            return None

        ltr = router_input.last_tool_result.lower()
        msg = router_input.user_message.lower()

        is_repair = any(kw in msg for kw in ["修", "诊断", "看下", "报错", "错误", "崩了", "挂了", "异常", "fix"])

        if not is_repair:
            return None

        wrf_fail = any(kw in ltr for kw in ["wrf", "rsl", "cfl", "namelist"])
        palm_fail = any(kw in ltr for kw in ["palm", "nan"])

        if wrf_fail and not palm_fail:
            return IntentResult(
                intent="wrf_diagnosis",
                confidence=0.85,
                stage="executing",
                skills_to_load=["wrf-diagnosis-and-repair"],
                tool_groups_to_enable=["case", "artifact", "wrf", "job", "knowledge"],
                reason="上下文: 上次工具结果包含 WRF 失败信息且用户请求诊断",
            )

        if palm_fail and not wrf_fail:
            return IntentResult(
                intent="palm_diagnosis",
                confidence=0.85,
                stage="executing",
                skills_to_load=["palm-diagnosis-and-repair"],
                tool_groups_to_enable=["case", "artifact", "palm", "job", "knowledge"],
                reason="上下文: 上次工具结果包含 PALM 失败信息且用户请求诊断",
            )

        return None

    @staticmethod
    def _check_active_case_and_continue(
        router_input: RouterInput,
    ) -> IntentResult | None:
        """已有 active_case 且用户说"继续" → 保持当前阶段。"""
        if not router_input.active_case:
            return None
        msg = router_input.user_message.lower()
        if "继续" in msg or "continue" in msg:
            stage = router_input.current_stage or "executing"
            return IntentResult(
                intent="general_chat",
                confidence=0.75,
                stage=stage,
                reason=f"上下文: 已有活跃案例且用户要求继续，保持当前阶段 {stage}",
            )
        return None
