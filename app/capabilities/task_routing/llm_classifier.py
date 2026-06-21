"""LLMClassifier — 第 3 层：LLM 分类兜底（占位实现）。

当前不接入真实 LLM，默认返回 general_chat。
后续接入时应使用精简 prompt（classify_intent.md）调用轻量模型。
"""

from __future__ import annotations

from app.capabilities.task_routing.models import IntentResult, RouterInput


class LLMClassifier:
    """LLM 意图分类器（占位）。"""

    def classify(self, router_input: RouterInput) -> IntentResult:
        """对输入进行分类。

        当前为占位实现，始终返回 general_chat, confidence=0.3。
        后续阶段接入真实 LLM 后替换此方法。
        """
        return IntentResult(
            intent="general_chat",
            confidence=0.3,
            stage="idle",
            reason="LLM classifier not implemented, defaulting to general_chat",
        )
