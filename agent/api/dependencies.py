"""Shared API dependencies and process-level runtime objects."""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path
from typing import TYPE_CHECKING

import yaml

from agent.records.agent_run_records import AgentRunExecutionManager

if TYPE_CHECKING:
    from agent.runtime import WPAgent


ROOT = Path(__file__).resolve().parents[2]
agent_run_manager = AgentRunExecutionManager()
stop_event = threading.Event()
init_lock = threading.Lock()
agent: "WPAgent | None" = None


# 加载 user_config.yaml。
def load_config() -> dict:
    from main import load_config as _load_config

    return _load_config()


# 将配置写回 user_config.yaml。
def save_config(config: dict) -> None:
    config_path = ROOT / "config" / "user_config.yaml"
    with open(config_path, "w", encoding="utf-8") as f:
        yaml.dump(
            config,
            f,
            default_flow_style=False,
            allow_unicode=True,
            sort_keys=False,
        )


# 抑制 agno 的噪声日志，让后端日志聚焦 WPAgent 自己的运行信息。
def init_agno_logging() -> None:
    logger = logging.getLogger("agno")
    logger.setLevel(logging.ERROR)
    for handler in logger.handlers:
        handler.setLevel(logging.ERROR)


# 初始化并返回全局 WPAgent 单例。
def get_agent() -> "WPAgent":
    global agent

    if agent is not None:
        return agent

    with init_lock:
        if agent is not None:
            return agent

        config = load_config()
        ai_cfg = config.get("ai", {})
        api_key = (
            ai_cfg.get("api_key", "")
            or os.environ.get("ANTHROPIC_API_KEY", "")
            or os.environ.get("OPENAI_API_KEY", "")
        )

        from agent.tools import collect_all_grouped_tools
        from agent.runtime import WPAgent

        init_agno_logging()
        memory_dir = str(ROOT / config.get("local", {}).get("memory_dir", "data/memory"))

        agent = WPAgent(
            api_key=api_key,
            provider=ai_cfg.get("provider"),
            model=ai_cfg.get("model"),
            base_url=ai_cfg.get("base_url"),
            max_tokens=ai_cfg.get("max_tokens"),
            temperature=ai_cfg.get("temperature"),
            context_window=ai_cfg.get("context_window"),
            compact_trigger_ratio=ai_cfg.get("compact_trigger_ratio"),
            compact_target_ratio=ai_cfg.get("compact_target_ratio"),
            tools=collect_all_grouped_tools(),
            memory_dir=memory_dir,
        )
        return agent
