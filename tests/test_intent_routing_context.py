"""意图分类生命周期上下文测试。"""

from types import SimpleNamespace

from agent.provider.errors import LLMServiceError
from app.capabilities.task_routing.classifier import classify_intent


class _FakeProvider:
    def __init__(self) -> None:
        self.messages = []
        self.include_system_prompt = None

    def chat(
        self,
        messages,
        tools=None,
        temperature=0,
        include_system_prompt=True,
    ):
        self.messages = messages
        self.include_system_prompt = include_system_prompt
        return SimpleNamespace(
            content=(
                '{"intent":"simulation_optimization","stage":"optimizing",'
                '"skills_to_load":["simulation-optimization"]}'
            )
        )


class _SequenceProvider:
    """Return predefined classifier responses and count retry attempts."""

    def __init__(self, contents: list[str]) -> None:
        self.contents = contents
        self.calls = 0

    def chat(
        self,
        messages,
        tools=None,
        temperature=0,
        include_system_prompt=True,
    ):
        content = self.contents[min(self.calls, len(self.contents) - 1)]
        self.calls += 1
        return SimpleNamespace(content=content)


# 验证“继续方案”一类输入会连同当前 WorkflowStep 交给分类器。
def test_classify_intent_includes_active_workflow_context():
    provider = _FakeProvider()

    result = classify_intent(
        provider,
        "继续方案A",
        routing_context=(
            "active_workflow_step=simulation-optimization\n"
            "workflow_step_status=blocked"
        ),
    )

    assert result["intent"] == "simulation_optimization"
    assert provider.include_system_prompt is False
    user_content = provider.messages[-1].content
    assert "你当前只执行意图分类" in user_content
    assert "active_workflow_step=simulation-optimization" in user_content
    assert "用户本轮输入：\n继续方案A" in user_content


# 验证没有生命周期上下文时也会在用户任务前重复分类边界。
def test_classify_intent_repeats_json_only_boundary_for_plain_input():
    provider = _FakeProvider()

    classify_intent(provider, "只给出 WRF 时间配置")

    user_content = provider.messages[-1].content
    assert user_content.startswith("你当前只执行意图分类")
    assert "不回答、分析或执行" in user_content
    assert user_content.endswith("只给出 WRF 时间配置")


# 验证合法 JSON 缺少必需字段时也会自动重试，而不是触发 KeyError。
def test_classify_intent_retries_structurally_invalid_json():
    provider = _SequenceProvider(
        [
            (
                '{"load_skill":{"skill_name":"simulation-optimization",'
                '"mode":"stage"}}'
            ),
            (
                '{"intent":"simulation_optimization","stage":"optimizing",'
                '"skills_to_load":["simulation-optimization"]}'
            ),
        ]
    )

    result = classify_intent(provider, "继续优化")

    assert provider.calls == 2
    assert result["intent"] == "simulation_optimization"
    assert result["skills_to_load"] == ["simulation-optimization"]


# 验证多次格式错误后仍返回完整结果，并保留可识别的 Skill 请求。
def test_classify_intent_falls_back_without_ending_agent_run():
    provider = _SequenceProvider(
        [
            (
                '{"load_skill":{"skill_name":"simulation-optimization",'
                '"mode":"stage"}}'
            )
        ]
    )

    result = classify_intent(provider, "加载 simulation-optimization")

    assert provider.calls == 3
    assert result["intent"] == "general_chat"
    assert result["stage"] == "idle"
    assert result["skills_to_load"] == ["simulation-optimization"]
    assert result["classification_status"] == "fallback"


# 验证 Provider 已耗尽网络重试后，分类器不会再次放大重试次数。
def test_classify_intent_does_not_retry_provider_failure():
    class _FailingProvider:
        def __init__(self) -> None:
            self.calls = 0

        def chat(self, *args, **kwargs):
            self.calls += 1
            raise LLMServiceError(
                "service unavailable",
                error_kind="connection",
                retryable=True,
            )

    provider = _FailingProvider()

    result = classify_intent(provider, "继续当前任务")

    assert provider.calls == 1
    assert result["classification_status"] == "fallback"
    assert result["intent"] == "general_chat"
