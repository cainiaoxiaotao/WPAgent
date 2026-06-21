"""Session 持久化记忆。

使用 Agno 的 JsonDb 将对话保存到本地 JSON 文件，
重启后 AI 能读取历史会话，实现跨 session 记忆。
"""

from __future__ import annotations

from pathlib import Path

from agno.db.json import JsonDb

MEMORY_DIR = Path(__file__).resolve().parent.parent.parent / "data" / "memory"
SESSION_TABLE = "wpa_sessions"


def get_db(memory_dir: str = "") -> JsonDb:
    """创建或返回 JsonDb session 存储实例。

    JsonDb 的 db_path 是目录路径，session_table 是文件名（不含 .json）。
    最终文件: {db_path}/{session_table}.json
    """
    d = Path(memory_dir) if memory_dir else MEMORY_DIR
    d.mkdir(parents=True, exist_ok=True)
    return JsonDb(
        db_path=str(d),
        session_table=SESSION_TABLE,
    )


def get_session_file(memory_dir: str = "") -> str:
    """获取 session 文件完整路径。"""
    d = Path(memory_dir) if memory_dir else MEMORY_DIR
    return str(d / f"{SESSION_TABLE}.json")
