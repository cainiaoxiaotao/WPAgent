"""WPAgent V4 入口 — AI 驱动的 WRF/PALM 模拟智能体。

用法:
    python main.py
    python main.py --list
    python main.py --resume
    python main.py --resume --project-id PROJECT_ID
    python main.py --resume --project-id PROJECT_ID --conversation-id CONVERSATION_ID
    python main.py --version
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from datetime import datetime
from pathlib import Path
from secrets import token_hex

from agent.output import ai_response, init_output, show_welcome, info, warn, prompt
from app.version import __version__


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
        print(f"[ERROR] 配置文件不存在: {config_path}")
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


# 生成当天日期字符串，用于 CLI 入口创建生命周期 ID。
def _today() -> str:
    """返回 yyyymmdd 格式的当前日期。"""
    return datetime.now().strftime("%Y%m%d")


# 生成精确到秒的时间字符串，用于创建生命周期 ID。
def _timestamp() -> str:
    """返回 yyyymmdd_HHMMSS 格式的当前时间。"""
    return datetime.now().strftime("%Y%m%d_%H%M%S")


# 生成短随机串，避免同一天内创建的生命周期 ID 冲突。
def _short_random() -> str:
    """返回短随机十六进制字符串。"""
    return token_hex(3)


# 按统一格式创建生命周期 ID。
def _new_id(prefix: str) -> str:
    """生成 {prefix}_{yyyymmdd_HHMMSS}_{short_random} 格式的 ID。"""
    return f"{prefix}_{_timestamp()}_{_short_random()}"


# CLI 入口先创建 Project 和 Conversation，然后把 ID 交给 Runtime 主链路。
def _create_cli_lifecycle(title: str) -> tuple[str, str]:
    """创建本次 main.py 交互使用的 Project 和 Conversation。"""
    from app.common.conversation import ConversationManager
    from app.common.project import ProjectManager

    project_id = _new_id("proj_cli")
    conversation_id = _new_id("conv_cli")
    ProjectManager.create_project(
        project_id,
        name=f"CLI Project {_today()}",
        description="Created by main.py CLI entry.",
        active_conversation_id=conversation_id,
        metadata={"entry": "main.py"},
    )
    ConversationManager.create_conversation(
        project_id,
        conversation_id,
        title=title or "CLI Conversation",
        metadata={"entry": "main.py"},
        make_active=True,
    )
    info(
        f"[RUN_CONTEXT] action=created entry=cli project_id={project_id} "
        f"conversation_id={conversation_id}"
    )
    return project_id, conversation_id


def _build_parser() -> argparse.ArgumentParser:
    """创建 WPAgent 命令行参数解析器。"""
    parser = argparse.ArgumentParser(
        description="WPAgent V4 — WRF/PALM 模拟智能体",
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"WPAgent {__version__}",
    )
    parser.add_argument(
        "-r",
        "--resume",
        action="store_true",
        help="恢复指定会话；未提供 ID 时恢复最近会话",
    )
    parser.add_argument("-pid", "--project-id", help="指定 Project ID")
    parser.add_argument("-cid", "--conversation-id", help="指定 Conversation ID")
    parser.add_argument(
        "-l",
        "--list",
        action="store_true",
        help="列出所有 Project 及其 Conversation",
    )
    return parser


def _validate_cli_args(
    parser: argparse.ArgumentParser,
    args: argparse.Namespace,
) -> None:
    """检查参数组合，拒绝含义不完整或互相冲突的输入。"""
    if args.list and (args.resume or args.project_id or args.conversation_id):
        parser.error("--list 不能与 --resume 或 ID 参数同时使用")
    if args.conversation_id and not args.project_id:
        parser.error("使用 --conversation-id 时必须同时提供 --project-id")
    if (args.project_id or args.conversation_id) and not args.resume:
        parser.error("--project-id 和 --conversation-id 只能与 --resume 一起使用")


def _conversation_activity_time(project_id: str, conversation) -> str:
    """返回 Conversation 元数据或最近消息中的最新时间。"""
    from app.common.message import MessageManager

    timestamps = [conversation.updated_at or conversation.created_at or ""]
    messages = MessageManager.list_messages(project_id, conversation.conversation_id)
    timestamps.extend(message.created_at for message in messages if message.created_at)
    return max(timestamps, default="")


def _list_lifecycle_entries() -> list[tuple[object, list[tuple[object, str]]]]:
    """读取全部 Project 和 Conversation，并按最近活动时间排序。"""
    from app.common.conversation import ConversationManager
    from app.common.project import ProjectManager

    entries: list[tuple[object, list[tuple[object, str]]]] = []
    for project_id in ProjectManager.list_projects():
        project = ProjectManager.get_project(project_id)
        if project is None:
            continue
        conversations: list[tuple[object, str]] = []
        for conversation_id in ConversationManager.list_conversations(project_id):
            conversation = ConversationManager.get_conversation(
                project_id,
                conversation_id,
            )
            if conversation is None:
                continue
            conversations.append((
                conversation,
                _conversation_activity_time(project_id, conversation),
            ))
        conversations.sort(key=lambda item: item[1], reverse=True)
        entries.append((project, conversations))
    entries.sort(
        key=lambda item: (
            item[1][0][1] if item[1] else item[0].updated_at,
        ),
        reverse=True,
    )
    return entries


def _print_lifecycle_list() -> None:
    """在终端列出全部 Project 及其 Conversation。"""
    entries = _list_lifecycle_entries()
    if not entries:
        print("No projects found.")
        return
    for project, conversations in entries:
        print(f"[Project] {project.project_id}  name={project.name}")
        if not conversations:
            print("  (no conversations)")
            continue
        for conversation, activity_time in conversations:
            print(
                f"  [Conversation] {conversation.conversation_id}  "
                f"title={conversation.title}  updated_at={activity_time}"
            )


def _resolve_resume_target(
    parser: argparse.ArgumentParser,
    project_id: str | None,
    conversation_id: str | None,
) -> tuple[str, str]:
    """按显式 ID 或最近活动时间确定需要恢复的 Conversation。"""
    from app.common.conversation import ConversationManager
    from app.common.project import ProjectManager

    if project_id and conversation_id:
        if ProjectManager.get_project(project_id) is None:
            parser.error(f"Project 不存在: {project_id}")
        if ConversationManager.get_conversation(project_id, conversation_id) is None:
            parser.error(f"Conversation 不存在: {conversation_id}")
        return project_id, conversation_id

    entries = _list_lifecycle_entries()
    if project_id:
        if ProjectManager.get_project(project_id) is None:
            parser.error(f"Project 不存在: {project_id}")
        entries = [item for item in entries if item[0].project_id == project_id]

    for project, conversations in entries:
        if conversations:
            return project.project_id, conversations[0][0].conversation_id
    parser.error("没有可恢复的 Conversation")
    raise AssertionError("argparse.error should terminate execution")


# 为一次 CLI 用户输入创建 AgentRun，并把运行结果写回 Conversation。
def _run_cli_agent_turn(
    agent,
    user_input: str,
    *,
    project_id: str,
    conversation_id: str,
) -> str:
    """执行一次 main.py 用户输入，并记录 AgentRun、Trace 和对话消息。"""
    from agent.records.agent_run_records import (
        cancel_agent_run,
        complete_agent_run,
        fail_agent_run,
        new_agent_run_id,
        start_agent_run,
    )
    from agent.records.conversation_records import (
        append_assistant_message,
        append_user_message,
        load_conversation_messages,
    )
    from agent.output import bind_agent_run_log, unbind_agent_run_log

    agent_run_id = new_agent_run_id()
    start_agent_run(
        project_id,
        conversation_id,
        agent_run_id=agent_run_id,
        trigger_type="cli_message",
        metadata={"entry": "main.py", "user_input_preview": user_input[:1000]},
    )
    log_token = bind_agent_run_log(
        project_id,
        conversation_id,
        agent_run_id,
        user_input[:1000],
    )
    user_message_saved = False

    try:
        append_user_message(
            project_id,
            conversation_id,
            user_input,
            agent_run_id=agent_run_id,
        )
        user_message_saved = True
        agent._messages = load_conversation_messages(project_id, conversation_id)
        content = agent.run(
            user_input,
            project_id=project_id,
            conversation_id=conversation_id,
            agent_run_id=agent_run_id,
            user_message_already_in_context=True,
        )
        if content.strip():
            append_assistant_message(
                project_id,
                conversation_id,
                content,
                agent_run_id=agent_run_id,
            )
        if content.strip() == "【用户中断】" or getattr(agent, "is_interrupted", False):
            cancel_agent_run(project_id, conversation_id, agent_run_id)
            info(f"[RUN_CONTEXT] action=cancelled agent_run_id={agent_run_id}")
            return content
        complete_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
            result_summary=content[:1000],
        )
        return content
    except KeyboardInterrupt:
        agent.interrupt()
        if not user_message_saved:
            append_user_message(
                project_id,
                conversation_id,
                user_input,
                agent_run_id=agent_run_id,
            )
        append_assistant_message(
            project_id,
            conversation_id,
            "【用户中断】",
            agent_run_id=agent_run_id,
        )
        cancel_agent_run(project_id, conversation_id, agent_run_id)
        info(f"[RUN_CONTEXT] action=cancelled_by_ctrl_c agent_run_id={agent_run_id}")
        return "【用户中断】"
    except Exception as exc:
        from agent.provider.errors import user_visible_agent_error

        failure_text = user_visible_agent_error(exc)
        if not user_message_saved:
            append_user_message(
                project_id,
                conversation_id,
                user_input,
                agent_run_id=agent_run_id,
            )
        append_assistant_message(
            project_id,
            conversation_id,
            failure_text,
            agent_run_id=agent_run_id,
            metadata={
                "error": True,
                "error_type": exc.__class__.__name__,
            },
        )
        fail_agent_run(
            project_id,
            conversation_id,
            agent_run_id,
            {"type": exc.__class__.__name__, "message": failure_text},
        )
        warn(failure_text)
        ai_response(failure_text)
        return failure_text
    finally:
        unbind_agent_run_log(log_token)


def main(argv: list[str] | None = None):
    """启动固定配置的 CLI 交互入口。"""
    parser = _build_parser()
    args = parser.parse_args(argv)
    _validate_cli_args(parser, args)

    if args.list:
        _print_lifecycle_list()
        return

    resume_target = None
    if args.resume:
        resume_target = _resolve_resume_target(
            parser,
            args.project_id,
            args.conversation_id,
        )

    config = load_config()

    # AI 配置（从嵌套结构读取）
    ai_cfg = config.get("ai", {})

    # 解析 API key（优先用环境变量）
    api_key = ai_cfg.get("api_key", "") or os.environ.get("ANTHROPIC_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")

    # 收集工具仓库。具体每轮暴露哪些工具由 RuntimePreparation 根据用户输入动态决定。
    from agent.tools import collect_all_grouped_tools

    all_tools = collect_all_grouped_tools()

    # 抑制 agno WARNING（在 agno 日志系统初始化之后）
    _init_agno_logging()

    log_dir = str(ROOT / config.get("local", {}).get("log_dir", "data/logs"))
    memory_dir = str(ROOT / config.get("local", {}).get("memory_dir", "data/memory"))

    # 创建 Agent
    from agent.runtime import WPAgent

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
        except Exception:
            # SshSkillClient 已经记录包含真实远程身份的失败日志。
            pass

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
        tools=all_tools,
        memory_dir=memory_dir,
    )

    if resume_target is None:
        cli_project_id, cli_conversation_id = _create_cli_lifecycle(
            "CLI 交互会话"
        )
    else:
        from app.common.project import ProjectManager

        cli_project_id, cli_conversation_id = resume_target
        ProjectManager.update_project(
            cli_project_id,
            {"active_conversation_id": cli_conversation_id},
        )
        info(
            f"[RUN_CONTEXT] action=resumed entry=cli "
            f"project_id={cli_project_id} "
            f"conversation_id={cli_conversation_id}"
        )

    while True:
        try:
            user_input = prompt("> ")
        except (EOFError, KeyboardInterrupt):
            break

        if user_input.lower() in ("exit", "quit"):
            break
        elif user_input.strip():
            _interactive_loop(
                agent,
                user_input,
                project_id=cli_project_id,
                conversation_id=cli_conversation_id,
            )
        else:
            continue


def _interactive_loop(
    agent,
    initial_input: str,
    *,
    project_id: str,
    conversation_id: str,
):
    """对话循环：AI 可以多次询问用户，直到任务完成。"""
    user_input = initial_input

    while user_input:
        content = _run_cli_agent_turn(
            agent,
            user_input,
            project_id=project_id,
            conversation_id=conversation_id,
        )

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


if __name__ == "__main__":
    main()
