"""项目状态持久化。

每个 Project 对应一个 `data/projects/{project_id}/` 目录，
存储 trial_counter、_TRIAL_STATE、_PLAN_STATE 等运行时状态，
确保重启后项目上下文不丢失。
"""

from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path

# ── 项目数据根目录 ──────────────────────────────────────────────────────────

_PROJECTS_ROOT = Path(__file__).resolve().parent.parent / "data" / "projects"

# ── 全局缓存（减少磁盘 I/O） ──────────────────────────────────────────────

_cache: dict[str, dict] = {}
_cache_lock = threading.Lock()


def _project_path(project_id: str) -> Path:
    return _PROJECTS_ROOT / project_id


def _state_path(project_id: str) -> Path:
    return _project_path(project_id) / "state.json"


# ── 公开 API ────────────────────────────────────────────────────────────────


def load_project_state(project_id: str) -> dict:
    """从磁盘加载项目状态，如不存在则返回默认状态。"""
    with _cache_lock:
        if project_id in _cache:
            return _cache[project_id]

        path = _state_path(project_id)
        if path.exists():
            try:
                with open(path, "r", encoding="utf-8") as f:
                    state = json.load(f)
                _cache[project_id] = state
                return state
            except (json.JSONDecodeError, OSError):
                pass

        # 默认状态
        state = {
            "project_id": project_id,
            "trial_counter": 0,
            "trial_state": {},
            "plan_state": {},
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
        }
        _cache[project_id] = state
        return state


def save_project_state(project_id: str, state: dict) -> None:
    """将项目状态持久化到磁盘。"""
    state["updated_at"] = datetime.now().isoformat()

    path = _state_path(project_id)
    path.parent.mkdir(parents=True, exist_ok=True)

    with _cache_lock:
        _cache[project_id] = dict(state)
        tmp = path.with_suffix(".json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=False, indent=2)
        tmp.replace(path)


def get_trial_counter(project_id: str) -> int:
    """获取当前 trial_counter。"""
    state = load_project_state(project_id)
    return state.get("trial_counter", 0)


def next_trial_index(project_id: str) -> int:
    """获取下一个 trial_index 并递增计数器。"""
    state = load_project_state(project_id)
    state["trial_counter"] = state.get("trial_counter", 0) + 1
    save_project_state(project_id, state)
    return state["trial_counter"]


def save_trial_state(project_id: str, trial_state: dict) -> None:
    """保存 _TRIAL_STATE 中与项目相关的部分。"""
    state = load_project_state(project_id)
    state["trial_state"] = trial_state
    save_project_state(project_id, state)


def load_trial_state(project_id: str) -> dict:
    """加载项目中保存的 _TRIAL_STATE。"""
    state = load_project_state(project_id)
    return state.get("trial_state", {})


def save_plan_state(project_id: str, plan_state: dict) -> None:
    """保存 _PLAN_STATE 中与项目相关的部分。"""
    state = load_project_state(project_id)
    state["plan_state"] = plan_state
    save_project_state(project_id, state)


def load_plan_state(project_id: str) -> dict:
    """加载项目中保存的 _PLAN_STATE。"""
    state = load_project_state(project_id)
    return state.get("plan_state", {})


def clear_project_state(project_id: str) -> None:
    """清除项目状态缓存和磁盘文件。"""
    with _cache_lock:
        _cache.pop(project_id, None)
    path = _state_path(project_id)
    if path.exists():
        path.unlink()
