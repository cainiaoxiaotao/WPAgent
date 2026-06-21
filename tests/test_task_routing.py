"""Phase 2 SimulationIntentRouter 测试。

测试覆盖：RuleMatcher、ContextReader、LLMClassifier 各层单元测试，
以及 SimulationIntentRouter 三层集成测试。
"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.capabilities.task_routing import (
    SimulationIntentRouter,
    IntentResult,
    RouterInput,
    RuleMatcher,
    ContextReader,
    LLMClassifier,
)


_RULES_PATH = (
    Path(__file__).resolve().parent.parent
    / "app"
    / "capabilities"
    / "task_routing"
    / "config"
    / "intent_rules.yaml"
)


@pytest.fixture
def router() -> SimulationIntentRouter:
    return SimulationIntentRouter(rules_path=_RULES_PATH)


# ═══════════════════════════════════════════════════════════════════
# 1. RuleMatcher 单元测试
# ═══════════════════════════════════════════════════════════════════


class TestRuleMatcher:
    def test_general_chat(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("你好")
        assert len(candidates) > 0
        assert candidates[0]["intent"] == "general_chat"

    def test_wrf_simulation(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("我想运行WRF模拟")
        assert len(candidates) > 0
        assert candidates[0]["intent"] == "wrf_simulation"

    def test_wrf_to_palm(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("用WRF驱动PALM做嵌套模拟")
        assert len(candidates) > 0
        assert candidates[0]["intent"] == "wrf_to_palm_simulation"

    def test_data_preparation(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("下载ERA5数据")
        assert len(candidates) > 0
        assert candidates[0]["intent"] == "data_preparation"

    def test_wrf_diagnosis(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("WRF崩了帮我诊断")
        assert len(candidates) > 0
        assert candidates[0]["intent"] == "wrf_diagnosis"

    def test_palm_diagnosis(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("PALM报错了")
        assert len(candidates) > 0
        assert candidates[0]["intent"] == "palm_diagnosis"

    def test_visualization(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("画一下结果")
        assert len(candidates) > 0
        assert candidates[0]["intent"] == "visualization"

    def test_empty_message_returns_no_candidates(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("")
        assert len(candidates) == 0

    def test_irrelevant_message_no_match(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("今天天气不错")
        assert len(candidates) == 0

    def test_multiple_matches_selects_highest_confidence(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("WRF模拟嵌套")
        # wrf_simulation (0.85) and wrf_to_palm_simulation (0.9) may both match
        top = candidates[0]
        assert top["confidence"] == max(c["confidence"] for c in candidates)

    def test_match_count_in_reason(self):
        matcher = RuleMatcher(rules_path=_RULES_PATH)
        candidates = matcher.match("你好你是谁")
        assert len(candidates) > 0
        assert "命中关键词" in candidates[0]["reason"]


# ═══════════════════════════════════════════════════════════════════
# 2. ContextReader 单元测试
# ═══════════════════════════════════════════════════════════════════


class TestContextReader:
    def test_last_tool_result_wrf_fail_to_wrf_diagnosis(self):
        reader = ContextReader()
        candidate = IntentResult(intent="general_chat", confidence=0.5, stage="idle")
        router_input = RouterInput(
            user_message="修一下",
            last_tool_result="WRF run failed with CFL error",
        )
        result = reader.refine(candidate, router_input)
        assert result.intent == "wrf_diagnosis"
        assert result.confidence >= 0.85

    def test_last_tool_result_palm_fail_to_palm_diagnosis(self):
        reader = ContextReader()
        candidate = IntentResult(intent="general_chat", confidence=0.5, stage="idle")
        router_input = RouterInput(
            user_message="修一下",
            last_tool_result="PALM simulation returned NaN values",
        )
        result = reader.refine(candidate, router_input)
        assert result.intent == "palm_diagnosis"
        assert result.confidence >= 0.85

    def test_no_repair_keyword_no_change(self):
        reader = ContextReader()
        candidate = IntentResult(intent="general_chat", confidence=0.5, stage="idle")
        router_input = RouterInput(
            user_message="你好",
            last_tool_result="WRF run failed",
        )
        result = reader.refine(candidate, router_input)
        assert result.intent == "general_chat"

    def test_active_case_continue_adjusts_stage(self):
        reader = ContextReader()
        candidate = IntentResult(intent="general_chat", confidence=0.5, stage="idle")
        router_input = RouterInput(
            user_message="继续",
            active_case={"case_id": "test_case"},
            current_stage="executing",
        )
        result = reader.refine(candidate, router_input)
        assert result.stage == "executing"


# ═══════════════════════════════════════════════════════════════════
# 3. LLMClassifier 单元测试
# ═══════════════════════════════════════════════════════════════════


class TestLLMClassifier:
    def test_returns_general_chat_with_low_confidence(self):
        classifier = LLMClassifier()
        result = classifier.classify(RouterInput(user_message="anything"))
        assert result.intent == "general_chat"
        assert result.confidence == 0.3
        assert "not implemented" in result.reason


# ═══════════════════════════════════════════════════════════════════
# 4. SimulationIntentRouter 集成测试
# ═══════════════════════════════════════════════════════════════════


class TestSimulationIntentRouter:
    def test_hello_maps_to_general_chat(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="你好"))
        assert result.intent == "general_chat"
        assert result.confidence >= 0.85

    def test_run_wrf_maps_to_wrf_simulation(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="我想运行WRF模拟"))
        assert result.intent == "wrf_simulation"
        assert result.confidence >= 0.85

    def test_wrf_to_palm_maps_correctly(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="用WRF驱动PALM做嵌套模拟"))
        assert result.intent == "wrf_to_palm_simulation"
        assert result.confidence >= 0.9

    def test_wrf_to_palm_no_palmpy_in_skills_to_load(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="用WRF驱动PALM做嵌套模拟"))
        assert "palmpy-workflow" not in result.skills_to_load
        assert "wrf4palm-workflow" not in result.skills_to_load

    def test_wrf_to_palm_palmpy_in_backend_skills(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="用WRF驱动PALM做嵌套模拟"))
        backend = result.backend_skills_to_load_by_parent
        assert "palm-driver-generation" in backend
        assert "palmpy-workflow" in backend["palm-driver-generation"]
        assert "wrf4palm-workflow" in backend["palm-driver-generation"]

    def test_data_preparation(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="下载ERA5数据"))
        assert result.intent == "data_preparation"
        assert result.confidence >= 0.85

    def test_wrf_diagnosis(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="WRF崩了帮我诊断"))
        assert result.intent == "wrf_diagnosis"
        assert result.confidence >= 0.85

    def test_palm_diagnosis(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="PALM报错了"))
        assert result.intent == "palm_diagnosis"
        assert result.confidence >= 0.85

    def test_visualization(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="画一下结果"))
        assert result.intent == "visualization"
        assert result.confidence >= 0.8

    def test_low_confidence_input_fallbacks(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="今天天气不错"))
        assert result.intent == "general_chat"

    def test_context_reader_refines_to_wrf_diagnosis(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(
            user_message="帮我修一下",
            last_tool_result="WRF job failed with CFL error",
        ))
        assert result.intent == "wrf_diagnosis"
        assert result.confidence >= 0.85

    def test_context_reader_refines_to_palm_diagnosis(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(
            user_message="修一下",
            last_tool_result="PALM simulation error: NaN detected",
        ))
        assert result.intent == "palm_diagnosis"
        assert result.confidence >= 0.85

    def test_output_fields_complete(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="WRF模拟"))
        d = result.to_dict()
        for field in (
            "intent",
            "confidence",
            "stage",
            "skills_to_load",
            "backend_skills_to_load_by_parent",
            "tool_groups_to_enable",
            "need_clarification",
            "questions",
            "reason",
        ):
            assert field in d, f"缺少输出字段: {field}"

    def test_project_explanation(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="介绍一下你们能做什么"))
        assert result.intent == "project_explanation"
        assert result.confidence >= 0.85

    def test_knowledge_management(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="查询知识库"))
        assert result.intent == "knowledge_management"
        assert result.confidence >= 0.85

    def test_evolution_management(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="查看Skill列表"))
        assert result.intent == "evolution_management"
        assert result.confidence >= 0.85

    def test_code_development_below_threshold(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message="调试一下代码"))
        assert result.intent == "code_development"
        assert result.confidence < 0.85  # code_development has base 0.7

    def test_router_initialisation_with_custom_path(self):
        router = SimulationIntentRouter(rules_path=_RULES_PATH)
        assert router is not None

    def test_empty_message(self, router: SimulationIntentRouter):
        result = router.classify(RouterInput(user_message=""))
        assert result.intent == "general_chat"

    # ── 修复误判: 7 个验收问题 ──

    def test_hello_with_wrf_task_not_general_chat(self, router: SimulationIntentRouter):
        """'你好，我想运行WRF模拟' → wrf_simulation（general_chat 不应覆盖明确任务）。"""
        result = router.classify(RouterInput(user_message="你好，我想运行WRF模拟"))
        assert result.intent == "wrf_simulation"
        assert result.confidence >= 0.85

    def test_wrf_palm_coupling(self, router: SimulationIntentRouter):
        """'我想做WRF和PALM耦合模拟' → wrf_to_palm_simulation（耦合词匹配）。"""
        result = router.classify(RouterInput(user_message="我想做WRF和PALM耦合模拟"))
        assert result.intent == "wrf_to_palm_simulation"
        assert result.confidence >= 0.9

    def test_wrf_palm_microclimate(self, router: SimulationIntentRouter):
        """'做一个WRF-PALM城市微气候模拟' → wrf_to_palm_simulation（WRF-PALM 耦合）。"""
        result = router.classify(RouterInput(user_message="做一个WRF-PALM城市微气候模拟"))
        assert result.intent == "wrf_to_palm_simulation"
        assert result.confidence >= 0.9

    def test_wrf_palm_boundary(self, router: SimulationIntentRouter):
        """'用WRF结果给PALM提供边界条件' → wrf_to_palm_simulation（边界条件）。"""
        result = router.classify(RouterInput(user_message="用WRF结果给PALM提供边界条件"))
        assert result.intent == "wrf_to_palm_simulation"
        assert result.confidence >= 0.9

    def test_palm_nan_repair(self, router: SimulationIntentRouter):
        """'PALM结果有NaN，修一下' → palm_diagnosis（diagnosis 优先于 generic simulation）。"""
        result = router.classify(RouterInput(user_message="PALM结果有NaN，修一下"))
        assert result.intent == "palm_diagnosis"
        assert result.confidence >= 0.85

    def test_wrf_done_visualize(self, router: SimulationIntentRouter):
        """'WRF运行完了，帮我画一下结果' → visualization（画图请求优先）。"""
        result = router.classify(RouterInput(user_message="WRF运行完了，帮我画一下结果"))
        assert result.intent == "visualization"
        assert result.confidence >= 0.8

    def test_code_development_priority(self, router: SimulationIntentRouter):
        """'帮我实现一个新功能' → code_development（优先于 project_explanation）。"""
        result = router.classify(RouterInput(user_message="帮我实现一个新功能"))
        assert result.intent == "code_development"

    # ── 修复误判: code_development 不能抢占领域任务 ──

    @pytest.mark.parametrize(
        ("message", "expected_intent"),
        [
            ("调试WRF报错", "wrf_diagnosis"),
            ("帮我调试PALM NaN问题", "palm_diagnosis"),
            ("实现WRF模拟", "wrf_simulation"),
            ("实现一个WRF到PALM的耦合模拟", "wrf_to_palm_simulation"),
            ("开发一个WRF模拟案例", "wrf_simulation"),
            ("写一个PALM namelist", "palm_simulation"),
            ("加一个WRF物理方案", "wrf_simulation"),
        ],
    )
    def test_code_development_does_not_override_domain_tasks(
        self,
        router: SimulationIntentRouter,
        message: str,
        expected_intent: str,
    ):
        result = router.classify(RouterInput(user_message=message))
        assert result.intent == expected_intent

    @pytest.mark.parametrize(
        "message",
        [
            "帮我修改代码",
            "给 Router 加一个接口",
            "实现 ArtifactManager 的 checksum 校验",
            "写一个 pytest 测试",
            "重构 app/common/state.py",
            "前端页面报错，帮我调试",
        ],
    )
    def test_code_development_positive_cases(
        self,
        router: SimulationIntentRouter,
        message: str,
    ):
        result = router.classify(RouterInput(user_message=message))
        assert result.intent == "code_development"
