"""意图分类 + 分类后处理。"""

from __future__ import annotations

import json
import re
from pathlib import Path

from agent.output import info
from agent.provider.base import Message
from agent.provider.errors import LLMServiceError
from agent.tools.group_registry import collect_tools_for_groups
from app.skills import SkillLoader


_MAX_CLASSIFICATION_ATTEMPTS = 3
_ALLOWED_INTENTS = {
    "wrf_simulation",
    "palm_simulation",
    "wrf_to_palm_simulation",
    "wrf_diagnosis",
    "palm_diagnosis",
    "visualization",
    "simulation_status",
    "simulation_optimization",
    "data_preparation",
    "knowledge_management",
    "evolution_management",
    "documentation_management",
    "code_development",
    "project_explanation",
    "general_chat",
}
_ALLOWED_STAGES = {
    "planning",
    "executing",
    "validating",
    "optimizing",
    "idle",
}


def _extract_json_from_llm(text: str) -> str:
    """从 LLM 回复中提取并清理 JSON 字符串。"""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r'^```\w*\s*', "", text)
        text = re.sub(r"\s*```$", "", text)
        text = text.strip()
    m = re.search(r"\{.*\}", text, re.DOTALL)
    if m:
        return m.group(0)
    return text


def _validate_intent_data(intent_data: object) -> list[str]:
    """Return structural errors in one parsed intent-classification result."""
    if not isinstance(intent_data, dict):
        return ["top-level JSON value must be an object"]

    errors: list[str] = []
    intent = intent_data.get("intent")
    stage = intent_data.get("stage")
    skill_names = intent_data.get("skills_to_load")
    if intent not in _ALLOWED_INTENTS:
        errors.append(f"intent is missing or unsupported: {intent!r}")
    if stage not in _ALLOWED_STAGES:
        errors.append(f"stage is missing or unsupported: {stage!r}")
    if not isinstance(skill_names, list) or any(
        not isinstance(name, str) or not name.strip()
        for name in skill_names
    ):
        errors.append("skills_to_load must be an array of non-empty strings")
    elif skill_names:
        available = set(SkillLoader().list_skill_names())
        unknown = sorted(set(skill_names) - available)
        if unknown:
            errors.append(f"skills_to_load contains unknown skills: {unknown}")
    return errors


def _fallback_intent_data(last_payload: object, reason: str) -> dict:
    """Build a non-throwing fallback while preserving a valid Skill request."""
    recovered_skills: list[str] = []
    if isinstance(last_payload, dict):
        load_skill = last_payload.get("load_skill")
        if isinstance(load_skill, dict):
            skill_name = load_skill.get("skill_name")
            available = set(SkillLoader().list_skill_names())
            if isinstance(skill_name, str) and skill_name in available:
                recovered_skills.append(skill_name)
    return {
        "intent": "general_chat",
        "stage": "idle",
        "skills_to_load": recovered_skills,
        "classification_status": "fallback",
        "classification_error": reason,
    }


def classify_intent(
    provider,
    user_input: str,
    routing_context: str = "",
) -> dict:
    """Classify intent without allowing malformed output to end AgentRun."""
    # info(f"[LLM_CLASSIFY] 输入: {user_input!r}")

    rule_path = Path(__file__).resolve().parent / "intent_rule.md"
    rule_text = rule_path.read_text(encoding="utf-8")
    # info(f"[LLM_CLASSIFY] 规则文件: {rule_path} ({len(rule_text)} chars)")

    classification_prefix = (
        "你当前只执行意图分类，不回答、分析或执行下面的业务任务。"
        "严格按 system 中的接口只返回一个 JSON 对象。\n\n"
    )
    contextual_input = classification_prefix + user_input
    if routing_context:
        contextual_input = classification_prefix + (
            "当前生命周期上下文（只用于理解‘继续’、‘方案A’等指代，不覆盖用户新要求）：\n"
            f"{routing_context}\n\n"
            f"用户本轮输入：\n{user_input}"
        )
    messages = [
        Message(role="system", content=rule_text),
        Message(role="user", content=contextual_input),
    ]
    # info("--------------------------------------------------------------------------------")
    # info("[LLM_CLASSIFY] 输入的 messages:")
    # info(json.dumps([m.to_dict() for m in messages], ensure_ascii=False, indent=2, default=str))
    # info("--------------------------------------------------------------------------------")
    attempt_messages = list(messages)
    last_payload: object = None
    last_error = "classification did not return a result"
    retry_prompt = (
        "上一次分类结果不符合接口要求。请严格只输出一个 JSON 对象，"
        "不要输出工具调用、Markdown、代码块、解释或额外文字。"
        "必须包含 intent、stage、skills_to_load 三个字段，例如："
        '{"intent":"general_chat","stage":"idle","skills_to_load":[]}'
    )

    for attempt in range(1, _MAX_CLASSIFICATION_ATTEMPTS + 1):
        response_content = ""
        try:
            response = provider.chat(
                attempt_messages,
                tools=None,
                temperature=0,
                include_system_prompt=False,
            )
            response_content = response.content or ""
            cleaned = _extract_json_from_llm(response_content)
            info(f"[LLM_CLASSIFY] {cleaned!r}")
            last_payload = json.loads(cleaned)
            errors = _validate_intent_data(last_payload)
            if not errors:
                return last_payload
            last_error = "; ".join(errors)
        except (json.JSONDecodeError, TypeError, ValueError) as exc:
            last_error = f"{exc.__class__.__name__}: {exc}"
        except LLMServiceError as exc:
            # Provider 已完成自己的网络重试。分类器不再套一层完整重试，
            # 否则一次服务故障会被放大成 attempts × provider attempts。
            last_error = (
                f"provider_error {exc.__class__.__name__}: {exc}"
            )
            break
        except Exception as exc:
            last_error = (
                f"provider_error {exc.__class__.__name__}: {exc}"
            )
            break

        if attempt < _MAX_CLASSIFICATION_ATTEMPTS:
            info(
                "[LLM_CLASSIFY] action=retry "
                f"attempt={attempt + 1}/{_MAX_CLASSIFICATION_ATTEMPTS} "
                f"reason={last_error!r}"
            )
            if response_content:
                attempt_messages.append(
                    Message(role="assistant", content=response_content)
                )
            attempt_messages.append(
                Message(
                    role="user",
                    content=f"{retry_prompt}\n具体错误：{last_error}",
                )
            )

    fallback = _fallback_intent_data(last_payload, last_error)
    info(
        "[LLM_CLASSIFY] action=fallback "
        f"skills={fallback['skills_to_load']!r} reason={last_error!r}"
    )
    return fallback


def prepare_runtime(
    intent_data: dict,
    skill_loader: SkillLoader,
    base_system_prompt: str = "",
) -> dict:
    """根据 LLM 分类结果加载 Skill、选择工具、构建 System Prompt。

    Args:
        intent_data: classify_intent 返回的分类结果
        skill_loader: SkillLoader 实例
        base_system_prompt: 基础系统提示词

    Returns:
        {
            "system_prompt": 注入 Skill 上下文后的完整提示词,
            "tool_group_names": 从 Skill metadata 提取的工具组名列表,
            "tool_functions": 通过 tool_group_names 筛选出的 Function 列表,
            "skills": 加载的 SkillDocument 列表,
        }
    """
    skill_names = intent_data.get("skills_to_load", [])

    # 第3类：空列表，无需加载任何 skill
    if not skill_names:
        return {
            "system_prompt": base_system_prompt,
            "tool_group_names": [],
            "tool_functions": [],
            "skills": [],
        }

    # 第1类：有 simulation-planning → 只加载 planning，其他 skill 动态延迟加载
    if "simulation-planning" in skill_names:
        skill_names = ["simulation-planning"]

    # 第2类 & 第1类：加载 skill（第2类通常只有一个）
    skill_docs = skill_loader.load_many_with_dependencies(skill_names)

    tool_group_names: list[str] = []
    for doc in skill_docs:
        tool_group_names.extend(doc.metadata.get("tool_groups", []))

    tool_functions = collect_tools_for_groups(tool_group_names)

    skill_context = SkillLoader.build_prompt_context(
        skill_docs, title="Loaded Top-Level Skills"
    )
    prompt_parts = [base_system_prompt]
    if skill_context:
        prompt_parts.append(skill_context)
    system_prompt = "\n\n".join(part for part in prompt_parts if part)

    return {
        "system_prompt": system_prompt,
        "tool_group_names": tool_group_names,
        "tool_functions": tool_functions,
        "skills": skill_docs,
    }
