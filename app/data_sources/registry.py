"""数据源注册表。

管理 config/sources/ 中的内置源和 data/sources/user_sources.yaml 中的用户发现源。
提供统一的查询、匹配和自注册 API。
"""

from __future__ import annotations

import os
import json
import fnmatch
from pathlib import Path
from typing import Any

import yaml

from app.data_sources.interface import FetchResult, DataSourceHandler


# ── 路径常量 ──────────────────────────────────────────────────────────

_PROJECT_ROOT = Path(__file__).resolve().parents[2]
_CONFIG_DIR = _PROJECT_ROOT / "config" / "sources"
_USER_SOURCES_FILE = _PROJECT_ROOT / "data" / "sources" / "user_sources.yaml"


# ── Handler 注册表（懒加载） ──────────────────────────────────────────

_HANDLER_CACHE: dict[str, type[DataSourceHandler]] = {}


def _discover_handlers():
    """自动发现 app/data_sources/handlers/ 下所有 Handler 实现。"""
    if _HANDLER_CACHE:
        return
    handlers_root = Path(__file__).parent / "handlers"
    if not handlers_root.exists():
        return
    for pyfile in handlers_root.rglob("*.py"):
        if pyfile.name == "__init__.py":
            continue
        rel = pyfile.relative_to(handlers_root).with_suffix("")
        module_path = "app.data_sources.handlers." + str(rel).replace(os.sep, ".")
        try:
            import importlib
            mod = importlib.import_module(module_path)
            for attr in dir(mod):
                cls = getattr(mod, attr)
                if isinstance(cls, type) and issubclass(cls, DataSourceHandler) and cls is not DataSourceHandler:
                    _HANDLER_CACHE[rel.as_posix().replace("/", ".")] = cls
        except Exception:
            pass  # 懒加载失败不阻塞


def _get_handler(handler_id: str) -> type[DataSourceHandler] | None:
    _discover_handlers()
    return _HANDLER_CACHE.get(handler_id)


# ── 注册表核心 ──────────────────────────────────────────────────────

_BUILTIN_CACHE: list[dict] | None = None


def _load_builtin() -> list[dict]:
    """扫描 config/sources/ 下所有 YAML 文件。"""
    global _BUILTIN_CACHE
    if _BUILTIN_CACHE is not None:
        return _BUILTIN_CACHE
    sources: list[dict] = []
    if not _CONFIG_DIR.exists():
        _BUILTIN_CACHE = sources
        return sources
    for yaml_file in sorted(_CONFIG_DIR.rglob("*.yaml")):
        try:
            with open(yaml_file, encoding="utf-8") as f:
                data = yaml.safe_load(f)
            if data and "id" in data:
                # 注入 data_type = 父目录名
                data["data_type"] = yaml_file.parent.name
                sources.append(data)
        except Exception:
            pass
    _BUILTIN_CACHE = sources
    return sources


def _load_user_sources() -> list[dict]:
    """读取用户注册的数据源。"""
    if not _USER_SOURCES_FILE.exists():
        return []
    try:
        with open(_USER_SOURCES_FILE, encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        return data.get("user_sources", [])
    except Exception:
        return []


def _save_user_sources(sources: list[dict]):
    """覆写用户数据源文件。"""
    _USER_SOURCES_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(_USER_SOURCES_FILE, "w", encoding="utf-8") as f:
        yaml.dump({"user_sources": sources}, f, allow_unicode=True, default_flow_style=False)


def list_sources(data_type: str | None = None) -> list[dict]:
    """列出所有可用数据源，可选按 data_type 过滤。

    Args:
        data_type: 过滤类型，如 "building" / "terrain" / "landuse" / "wrf_input"。None 返回全部。

    Returns:
        源配置 dict 列表，每项含 id / name / description / category / capabilities / data_type
    """
    builtin = _load_builtin()
    user = _load_user_sources()
    all_sources = builtin + user
    if data_type:
        all_sources = [s for s in all_sources if s.get("data_type") == data_type]
    # 精简返回（去掉详细 parameters）
    result = []
    for s in all_sources:
        result.append({
            "id": s["id"],
            "name": s.get("name", ""),
            "description": s.get("description", "").split("\n")[0].strip(),
            "category": s.get("category", "unknown"),
            "data_type": s.get("data_type", ""),
            "capabilities": s.get("capabilities", []),
            "limitations": s.get("limitations", []),
        })
    return result


def inspect_source(source_id: str) -> dict | None:
    """查看某数据源的完整信息（含参数定义）。"""
    for s in _load_builtin() + _load_user_sources():
        if s["id"] == source_id:
            return s
    return None


def resolve_target_dir(source_id: str, target_dir: str = "") -> str:
    """解析 target_dir。如果未指定，按 data_type 从配置获取默认路径。

    规则:
      - target_dir 非空 → 直接使用（显式指定优先）
      - target_dir 为空 → data.sources.base_dir / data_type
      - 配置不存在 → 回退 data/sources/{data_type}/

    Args:
        source_id: 数据源 ID（如 "cdwl", "osm", "srtm"）
        target_dir: 调用方指定的输出目录，空字符串表示自动解析

    Returns:
        解析后的目录路径（字符串），解析失败时返回空字符串
    """
    if target_dir:
        return target_dir

    config = inspect_source(source_id)
    if not config:
        return ""

    data_type = config.get("data_type", "")
    if not data_type:
        return ""

    # 从 user_config.yaml 读取 data.sources 配置
    config_path = _PROJECT_ROOT / "config" / "user_config.yaml"
    try:
        with open(config_path, encoding="utf-8") as f:
            user_config = yaml.safe_load(f) or {}
        sources_cfg = user_config.get("data", {}).get("sources", {})
        base_dir = sources_cfg.get("base_dir", "data/sources")
        sub_dir = sources_cfg.get(data_type, data_type)
        resolved = _PROJECT_ROOT / base_dir / sub_dir
    except Exception:
        # 回退到 data/sources/{data_type}/
        resolved = _PROJECT_ROOT / "data" / "sources" / data_type

    resolved.mkdir(parents=True, exist_ok=True)
    return str(resolved)


def fetch_data(source_id: str, params: dict, target_dir: str) -> FetchResult:
    """获取数据。自动查找 handler 并执行。

    Args:
        source_id: 数据源 ID（如 "osm", "srtm", "esri"）
        params: 实际参数（会与源定义中的默认值合并）
        target_dir: 输出目录（为空时自动按 data_type 解析默认路径）

    Returns:
        FetchResult
    """
    # 查注册表
    config = inspect_source(source_id)
    if not config:
        return FetchResult.failed(
            message=f"数据源 '{source_id}' 不存在。先用 list_sources() 查看可用源。",
            errors=[f"Unknown source_id: {source_id}"],
        )

    # 找 handler
    handler_id = config.get("handler", "")
    handler_cls = _get_handler(handler_id)
    if not handler_cls:
        return FetchResult.failed(
            message=f"数据源 '{source_id}' 的 handler '{handler_id}' 未实现",
            errors=[f"Handler not found: {handler_id}"],
        )

    # 合并参数：只把参数定义中的 default 当作实际值。
    # 没有 default 的 schema 说明不能传给 handler，否则 handler 会收到 dict 而不是业务值。
    merged: dict[str, Any] = {}
    for k, v in config.get("parameters", {}).items():
        if isinstance(v, dict) and "default" in v:
            merged[k] = v["default"]
    merged.update(params)

    # 解析 target_dir（空时自动按 data_type 确定默认路径）
    target_dir = resolve_target_dir(source_id, target_dir)
    if not target_dir:
        return FetchResult.failed(
            message=f"无法确定输出目录: 数据源 '{source_id}' 的 data_type 未知",
        )

    # 创建输出目录
    Path(target_dir).mkdir(parents=True, exist_ok=True)

    # 执行
    handler = handler_cls()
    try:
        return handler.fetch(config, merged, target_dir)
    except Exception as e:
        return FetchResult.failed(message=f"fetch_data 执行异常: {e}", errors=[str(e)])


def register_source(source_id: str, info: dict, overwrite: bool = False) -> dict:
    """注册一个新的数据源。

    如果 source_id 已存在且 overwrite=False，返回冲突信息。
    如果 overwrite=True，更新已有配置。

    Args:
        source_id: 新数据源的唯一 ID
        info: 源配置 dict（必须含 name / data_type / handler / capabilities）
        overwrite: 是否覆盖已有

    Returns:
        {"status": "created"|"updated"|"skipped", "source_id": str}
    """
    info["id"] = source_id

    # 检查冲突
    existing = inspect_source(source_id)
    if existing:
        source_origin = "builtin" if existing.get("data_type") in [
            s.get("data_type") for s in _load_builtin() if s["id"] == source_id
        ] else "user"
        if source_origin == "builtin":
            return {"status": "skipped", "source_id": source_id,
                    "message": f"内置源 '{source_id}' 不可覆盖"}
        if not overwrite:
            return {"status": "skipped", "source_id": source_id,
                    "message": f"数据源 '{source_id}' 已存在。如需覆盖请设置 overwrite=True"}

    user_sources = _load_user_sources()
    # 更新或追加
    for i, s in enumerate(user_sources):
        if s["id"] == source_id:
            if overwrite:
                user_sources[i] = info
                _save_user_sources(user_sources)
                return {"status": "updated", "source_id": source_id}
            break
    else:
        info["auto_discovered"] = True
        from datetime import date
        info["discover_date"] = date.today().isoformat()
        user_sources.append(info)
        _save_user_sources(user_sources)
        return {"status": "created", "source_id": source_id}

    return {"status": "skipped", "source_id": source_id, "message": "未变更"}


# ── 工具导出 ──────────────────────────────────────────────────────────

REGISTRY_TOOLS = [
    list_sources,
    inspect_source,
    fetch_data,
    register_source,
]
