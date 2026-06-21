"""SimulationIntentRouter — 三层意图路由主入口。

三层策略：
  第 1 层 — 规则匹配（RuleMatcher）
    基于 keywords 子串匹配，覆盖高频明确意图。
    置信度 >= 0.85 时直接返回，不走后续。

  第 2 层 — 上下文修正（ContextReader）
    结合 current_stage、active_case、last_tool_result 修正意图。
    不调用 LLM，纯规则判断。

  第 3 层 — LLM 分类兜底（LLMClassifier）
    规则和上下文都无法确定时回退到 LLM。
    当前为占位实现，返回 general_chat。
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from app.capabilities.task_routing.models import IntentResult, RouterInput
from app.capabilities.task_routing.rule_matcher import RuleMatcher
from app.capabilities.task_routing.context_reader import ContextReader
from app.capabilities.task_routing.llm_classifier import LLMClassifier

_CONFIDENCE_THRESHOLD_DIRECT_RETURN = 0.85


class SimulationIntentRouter:
    """三层模拟意图路由器。"""

    def __init__(
        self,
        rules_path: str | Path | None = None,
    ) -> None:
        if rules_path is None:
            rules_path = Path(__file__).parent / "config" / "intent_rules.yaml"
        self._rules_path = Path(rules_path)
        self._rules: dict[str, Any] = self._load_rules(self._rules_path)
        self._rule_matcher = RuleMatcher(rules_path=self._rules_path)
        self._context_reader = ContextReader()
        self._llm_classifier = LLMClassifier()

    @staticmethod
    def _load_rules(path: Path) -> dict[str, Any]:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    def classify(self, router_input: RouterInput) -> IntentResult:
        """三层意图分类主入口。"""
        # ── 第 1 层：规则匹配 ──
        candidates = self._rule_matcher.match(router_input.user_message)

        if candidates:
            top = candidates[0]
            result = self._to_result(top)

            if top["confidence"] >= _CONFIDENCE_THRESHOLD_DIRECT_RETURN:
                return result

            # ── 第 2 层：上下文修正 ──
            refined = self._context_reader.refine(result, router_input)

            if refined.confidence >= _CONFIDENCE_THRESHOLD_DIRECT_RETURN:
                return refined

            # ── 第 3 层：LLM 兜底 ──
            llm_result = self._llm_classifier.classify(router_input)
            if llm_result.confidence > refined.confidence:
                return llm_result
            return refined

        # 无规则命中，尝试纯上下文推断
        dummy = IntentResult(
            intent="general_chat", confidence=0.0, stage="idle", reason="无规则命中"
        )
        context_result = self._context_reader.refine(dummy, router_input)
        if context_result.confidence >= 0.7:
            return context_result

        return self._llm_classifier.classify(router_input)

    def _to_result(self, candidate: dict[str, Any]) -> IntentResult:
        """将规则候选字典转为 IntentResult，从预加载的 rules 中读取填充。"""
        config = self._rules.get(candidate["intent"], {})

        return IntentResult(
            intent=candidate["intent"],
            confidence=candidate["confidence"],
            stage=config.get("stage", "idle"),
            skills_to_load=list(config.get("skills_to_load", [])),
            backend_skills_to_load_by_parent=dict(
                config.get("backend_skills_to_load_by_parent", {})
            ),
            tool_groups_to_enable=list(config.get("tool_groups_to_enable", [])),
            reason=candidate.get("reason", ""),
        )
