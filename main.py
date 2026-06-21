"""WPAgent V4 入口 — AI 驱动的 WRF/PALM 模拟智能体。

用法:
    # 交互模式（经典用法）
    python main.py

    # 单次运行
    python main.py --input "成都区域 2025-01-08 00:00 3小时 WRF模拟 4层嵌套"

    # 恢复之前中断的状态
    python main.py --resume
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

from agent.output import init_output, show_welcome, session_start, session_end, info, warn, prompt

# ── System Prompt 加载 ─────────────────────────────────────────────────────


def _load_system_prompt(config: dict) -> str:
    """加载 config/system_prompt.md 模板，渲染动态变量后返回。

    文件不存在时回退到内置 DEFAULT_SYSTEM_PROMPT。
    """
    from string import Template

    # 内置回退
    _fallback = (
        "你是 WRF/PALM 气象模拟智能体。\n\n"
        "## 核心规则\n"
        "- 先调用 check_remote_env 检查环境\n"
        "- 调用 decompose_task 分解任务后按步骤执行\n"
        "- 每步调用 update_step_status 更新状态\n"
        "- WRF: 生成 namelist 后先 validate_namelist_config 再 run_wrf\n"
        "- PALM: 三步流水线 PALMPY → WRF4PALM → PALM\n"
        "- 失败时先诊断再修复\n"
        "- 完成后调用 reflect_on_completion 回顾总结\n"
        "- 回复用中文，简洁专业，不要输出原始 JSON"
    )

    prompt_path = Path(__file__).resolve().parent / "config" / "system_prompt.md"
    if not prompt_path.exists():
        info("system_prompt.md 不存在，使用内置默认提示词")
        return _fallback

    try:
        with open(prompt_path, encoding="utf-8") as f:
            tpl = Template(f.read())

        env_vars = {
            "data_type": config.get("data", {}).get("type", "ERA5"),
            "data_local_path": config.get("data", {}).get("local_path", "N/A"),
            "data_remote_path": config.get("data", {}).get("remote_path", "N/A"),
            "wrf_home": config.get("wrf", {}).get("home", "/home/zuofengtao/Build_WRF"),
            "wps_dir": config.get("wrf", {}).get("wps_dir", "WPS"),
            "wrf_run_dir": config.get("wrf", {}).get("wrf_run_dir", "WRF/test/em_real"),
            "palm_home": config.get("palm", {}).get("home", "${wrf_home}/PALM"),
            "palm_run_dir": config.get("palm", {}).get("palm_run_dir", "PALM/current_run"),
            "ssh_alias": config.get("server", {}).get("ssh_alias", "wrf-server"),
        }
        return tpl.safe_substitute(**env_vars)
    except Exception as e:
        warn(f"加载 system_prompt.md 失败: {e}，使用内置默认提示词")
        return _fallback


# ── 问答检测 ────────────────────────────────────────────────────────────────

_QUESTION_MARKERS = (
    "什么", "为什么", "怎么", "咋", "啥", "能否",
    "是否", "是不是", "有没有", "多少", "哪",
)


def _is_question(text: str) -> bool:
    """检测用户输入是否为提问。"""
    t = text.strip()
    if not t:
        return False
    if any(t.startswith(m) or t.startswith(m + "是") for m in _QUESTION_MARKERS):
        return True
    if t.endswith("吗") or t.endswith("呢") or t.endswith("？") or t.endswith("?"):
        return True
    if "怎么回事" in t or "是什么" in t or "什么情况" in t:
        return True
    return False

# 将项目根目录加入 Python 路径
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

# 全局抑制 agno 日志噪声（重复工具名 warning 等）


class _SuppressAgnoWarning(logging.Filter):
    """只允许 ERROR 及以上级别的日志通过。"""
    def filter(self, record):
        return record.levelno >= logging.ERROR


def _init_agno_logging():
    """在 agno 完成日志初始化后再次抑制其 WARNING 输出。"""
    _logger = logging.getLogger("agno")
    _logger.setLevel(logging.ERROR)
    # 已存在的 handler 不受 setLevel 影响，加 filter 兜底
    if not any(isinstance(h, _SuppressAgnoWarning) for h in _logger.filters):
        _logger.addFilter(_SuppressAgnoWarning())


def load_config(config_path: str = "") -> dict:
    """加载 YAML 配置文件。"""
    if not config_path:
        config_path = str(ROOT / "config" / "user_config.yaml")

    try:
        import yaml
        with open(config_path, encoding="utf-8") as f:
            return yaml.safe_load(f)
    except ImportError:
        # 没有 PyYAML 时用简单读取
        return _simple_yaml_read(config_path)
    except FileNotFoundError:
        print(f"[错误] 配置文件不存在: {config_path}")
        sys.exit(1)


def _simple_yaml_read(path: str) -> dict:
    """极简 YAML 读取（只支持本配置文件格式）。"""
    config = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip()
            if not line or line.startswith("#"):
                continue
            if ":" in line:
                key, _, value = line.partition(":")
                key = key.strip()
                value = value.strip().strip('"').strip("'")
                config[key] = value
    return config


def main():
    parser = argparse.ArgumentParser(description="WPAgent V4 — WRF/PALM 模拟智能体")
    parser.add_argument("--input", "-i", help="自然语言输入，如 '成都区域 4层嵌套 WRF 模拟'")
    parser.add_argument("--resume", action="store_true", help="恢复之前中断的状态")
    parser.add_argument("--config", "-c", help="配置文件路径", default="")
    parser.add_argument("--state-dir", help="状态保存目录")
    parser.add_argument("--server", action="store_true", help="以 HTTP API 服务器模式启动")
    parser.add_argument("--port", type=int, default=8000, help="服务器端口（与 --server 合用）")
    args = parser.parse_args()

    # ── API 服务器模式 ────────────────────────────────────────────────────
    if args.server:
        from agent.server import start as start_server
        start_server(port=args.port)
        return

    # 加载配置
    config = load_config(args.config)

    # AI 配置（从嵌套结构读取）
    ai_cfg = config.get("ai", {})

    # 解析 API key（优先用环境变量）
    api_key = ai_cfg.get("api_key", "") or os.environ.get("ANTHROPIC_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")

    # 收集工具仓库。具体每轮暴露哪些工具由 RuntimePreparation 根据用户输入动态决定。
    from agent.tools import collect_all_grouped_tools

    all_tools = collect_all_grouped_tools()

    # 抑制 agno WARNING（在 agno 日志系统初始化之后）
    _init_agno_logging()

    state_dir = args.state_dir or str(ROOT / config.get("local", {}).get("state_dir", "data/state"))
    log_dir = str(ROOT / config.get("local", {}).get("log_dir", "data/logs"))
    memory_dir = str(ROOT / "data" / "memory")

    # 加载 system prompt（优先从文件，回退到内置默认）
    system_prompt = config.get("system_prompt") or _load_system_prompt(config)

    # 创建 Agent
    from agent.runtime import WpaAgent

    # 初始化输出/日志管理器并显示欢迎面板
    init_output(log_dir)
    show_welcome()

    # 启动时预建 SSH 连接
    from app.services.ssh_skill_client import get_shared_client, close_shared_clients
    import atexit
    atexit.register(close_shared_clients)

    ssh_alias = config.get("server", {}).get("ssh_alias", "")
    if ssh_alias:
        try:
            get_shared_client(ssh_alias)
            info(f"SSH 连接已建立 ({ssh_alias})")
        except Exception as e:
            warn(f"SSH 连接失败 ({ssh_alias}): {e}，后续工具将按需重试")

    agent = WpaAgent(
        api_key=api_key,
        model=ai_cfg.get("model", "deepseek-v4-flash"),
        base_url=ai_cfg.get("base_url", ""),
        system_prompt=system_prompt,
        tools=all_tools,
        memory_dir=memory_dir,
    )

    # 获取用户输入
    if args.resume:
        session_start("恢复之前中断的工作")
        agent.run("继续之前未完成的工作")
        session_end()
        return

    if args.input:
        _interactive_loop(agent, args.input, echo=True)

    while True:
        try:
            user_input = prompt("> ")
        except (EOFError, KeyboardInterrupt):
            break

        if user_input.lower() in ("exit", "quit"):
            break
        elif user_input.strip():
            _interactive_loop(agent, user_input)
        else:
            continue


def _interactive_loop(agent, initial_input: str, echo: bool = False):
    """对话循环：AI 可以多次询问用户，直到任务完成。"""
    session_start(initial_input)
    if echo:
        from agent.output import _get
        _get().user_input(initial_input)
    try:
        user_input = initial_input

        while user_input:
            # 检测提问 → 切问答模式（仅回答，不执行工具）
            if _is_question(user_input):
                agent.set_mode("qa")

            content = agent.run(user_input)

            # 恢复普通模式
            agent.set_mode("normal")

            # AI 询问用户 → 等待输入
            if "【询问用户】" in content:
                try:
                    user_input = prompt("> ")
                except (EOFError, KeyboardInterrupt):
                    break
                if user_input.lower() in ("exit", "quit"):
                    break
                continue

            # AI 标记完成 → 结束
            if "【完成】" in content or "【结束】" in content:
                break

            # 其他情况 → 回到 > 等待用户输入
            break
    finally:
        session_end()


if __name__ == "__main__":
    main()
