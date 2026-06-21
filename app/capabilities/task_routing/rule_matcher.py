"""RuleMatcher — 第 1 层：基于关键词和优先级的规则匹配。

策略：
  1. 基本关键词子串匹配（大小写不敏感）
  2. WRF+PALM+耦合词 复合匹配（wrf_to_palm_simulation）
  3. code_development 受控匹配：必须是代码语境，不能抢占 WRF/PALM 领域任务
  4. 排除 general_chat（当有任何其他 intent 匹配时）
  5. 按 (priority, -confidence, -match_count) 排序
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


# WRF+PALM+耦合词 → wrf_to_palm_simulation 复合匹配
_COUPLING_WORDS = [
    "耦合", "嵌套", "驱动", "边界", "提供边界", "提供边界条件", "wrf到palm",
    "wrf-palm", "wrf/palm", "wrf4palm",
    "动态驱动", "静态驱动", "driver",
]

_DOMAIN_WORDS = [
    "wrf", "palm", "namelist", "物理方案", "模拟", "案例",
    "nan", "cfl", "rsl",
    "边界条件", "耦合", "嵌套", "驱动", "微气候", "大涡", "les",
]

_CODE_ACTION_WORDS = [
    "修改", "改", "实现", "开发", "调试", "写一个", "加一个", "新增",
    "重构", "修复", "写", "加",
]

_CODE_OBJECT_WORDS = [
    "代码", "函数", "类", "api", "接口", "模块", "文件", "脚本",
    "测试", "单元测试", "pytest", "bug", "重构", "repository", "repo",
    "程序", "后端", "前端", "service", "manager", "router", ".py",
    "artifactmanager", "statemanager", "checksum", "页面", "功能",
]


class RuleMatcher:
    """关键词规则匹配器。"""

    def __init__(self, rules_path: str | Path | None = None) -> None:
        if rules_path is None:
            rules_path = Path(__file__).parent / "config" / "intent_rules.yaml"
        self._rules = self._load(rules_path)

    @staticmethod
    def _load(path: Path) -> dict[str, Any]:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f)

    def _priority(self, intent: str) -> int:
        return self._rules.get(intent, {}).get("priority", 50)

    def match(self, user_message: str) -> list[dict[str, Any]]:
        """对 user_message 执行规则匹配。

        返回按 (priority, -confidence, -match_count) 排序的候选列表。
        当有非 general_chat 候选时，自动排除 general_chat。
        """
        msg_lower = user_message.lower()
        candidates: list[dict[str, Any]] = []

        # ── 1. 基本关键词匹配 ──
        for intent, config in self._rules.items():
            # code_development 不能靠“实现 / 调试 / 开发 / 写一个”等泛词直接命中。
            # 该意图由下面的受控规则单独判断，避免抢占 WRF/PALM 领域任务。
            if intent == "code_development":
                continue
            matched: list[str] = []
            for kw in config.get("keywords", []):
                if kw.lower() in msg_lower:
                    matched.append(kw)
            if matched:
                candidates.append({
                    "intent": intent,
                    "confidence": config["confidence"],
                    "matched_keywords": matched,
                    "match_count": len(matched),
                    "reason": f"命中关键词: {', '.join(matched)}",
                })

        # ── 2. 复合匹配：WRF + PALM + 耦合词 → wrf_to_palm_simulation ──
        has_wrf = "wrf" in msg_lower
        has_palm = "palm" in msg_lower
        matched_coupling = [cw for cw in _COUPLING_WORDS if cw.lower() in msg_lower]

        if has_wrf and has_palm and matched_coupling:
            candidates.append({
                "intent": "wrf_to_palm_simulation",
                "confidence": 0.95,
                "matched_keywords": ["wrf", "palm"] + matched_coupling,
                "match_count": 2 + len(matched_coupling),
                "reason": f"复合匹配: 同时出现 WRF、PALM 和耦合关键词: {', '.join(matched_coupling)}",
            })

        # ── 3. 受控匹配：代码开发 ──
        if self._is_code_development(msg_lower):
            candidates.append({
                "intent": "code_development",
                "confidence": self._rules["code_development"]["confidence"],
                "matched_keywords": ["code_context"],
                "match_count": 1,
                "reason": "受控匹配: 出现代码动作和代码对象，且不属于 WRF/PALM 领域任务",
            })

        # ── 4. 排除 general_chat（当有其他 intent 匹配时） ──
        non_general = [c for c in candidates if c["intent"] != "general_chat"]
        if non_general:
            candidates = non_general

        # ── 5. 按 intent 去重（保留置信度最高的那个） ──
        seen: dict[str, dict[str, Any]] = {}
        for c in candidates:
            intent = c["intent"]
            if intent not in seen or c["confidence"] > seen[intent]["confidence"]:
                seen[intent] = c
        candidates = list(seen.values())

        # ── 6. 排序：(priority, -confidence, -match_count) ──
        candidates.sort(key=lambda c: (
            self._priority(c["intent"]),
            -c["confidence"],
            -c["match_count"],
        ))

        return candidates

    @staticmethod
    def _is_code_development(msg_lower: str) -> bool:
        """判断是否为真正代码开发请求。

        “实现 / 开发 / 调试 / 写一个 / 加一个”在模拟任务中也很常见，
        所以必须同时满足：
          1. 不包含 WRF/PALM/namelist/物理方案等领域词；
          2. 包含代码动作词；
          3. 包含代码对象词。
        """
        if any(word in msg_lower for word in _DOMAIN_WORDS):
            return False

        has_action = any(word in msg_lower for word in _CODE_ACTION_WORDS)
        has_object = any(word in msg_lower for word in _CODE_OBJECT_WORDS)
        return has_action and has_object
