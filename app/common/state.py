"""StateManager — JSON 文件读写的公共基础设施。

提供原子写入、路径校验（防止路径逃逸）等基础方法。
所有路径必须限制在 data/projects 下。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import time
from typing import Any
from uuid import uuid4


class PathEscapeError(ValueError):
    """当试图访问 projects 根目录之外的路径时抛出。"""
    pass


class StateManager:
    """JSON 状态文件读写管理器。

    所有文件操作都严格限制在 projects 根目录下。
    """

    # 可覆盖的 projects 根目录（测试时替换为 tmp_path）
    _projects_root: Path | None = None

    @classmethod
    def _get_root(cls) -> Path:
        if cls._projects_root is not None:
            return cls._projects_root
        v4_root = Path(__file__).resolve().parent.parent.parent
        return v4_root / "data" / "projects"

    @classmethod
    def _resolve(cls, *parts: str) -> Path:
        """拼接并校验路径是否在 projects 根目录内。"""
        root = cls._get_root()
        path = root.joinpath(*parts).resolve()
        try:
            path.relative_to(root.resolve())
        except ValueError:
            raise PathEscapeError(
                f"路径逃逸拒绝: {path} 不在 {root} 下"
            )
        return path

    @classmethod
    def ensure_dir(cls, *parts: str) -> Path:
        """确保目录存在并返回其 Path。"""
        d = cls._resolve(*parts)
        d.mkdir(parents=True, exist_ok=True)
        return d

    @classmethod
    def exists(cls, *parts: str) -> bool:
        """检查文件或目录是否存在。"""
        return cls._resolve(*parts).exists()

    @classmethod
    def load_json(cls, *parts: str) -> dict[str, Any] | list | None:
        """加载 JSON 文件，不存在时返回 None。"""
        path = cls._resolve(*parts)
        if not path.exists():
            return None
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            return None

    @classmethod
    def save_json(cls, data: Any, *parts: str) -> None:
        """使用唯一临时文件原子写入，并重试 Windows 的短暂替换冲突。"""
        path = cls._resolve(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        # 临时文件名保持很短，避免深层生命周期目录在 Windows 下超过路径上限。
        tmp = path.parent / f".tmp_{uuid4().hex[:8]}"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            for attempt in range(5):
                try:
                    os.replace(tmp, path)
                    return
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(0.01 * (attempt + 1))
        finally:
            if tmp.exists():
                tmp.unlink(missing_ok=True)

    @classmethod
    def append_jsonl(cls, record: dict[str, Any], *parts: str) -> None:
        """追加一行 JSONL 到文件。"""
        path = cls._resolve(*parts)
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    @classmethod
    def read_jsonl(cls, *parts: str) -> list[dict[str, Any]]:
        """读取 JSONL 文件的所有行。"""
        path = cls._resolve(*parts)
        if not path.exists():
            return []
        records: list[dict[str, Any]] = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    try:
                        records.append(json.loads(line))
                    except json.JSONDecodeError:
                        pass
        return records

    @classmethod
    def delete_path(cls, *parts: str) -> None:
        """删除文件或空目录。"""
        path = cls._resolve(*parts)
        if path.is_file():
            path.unlink()
        elif path.is_dir():
            path.rmdir()

    @classmethod
    def delete_tree(cls, *parts: str) -> bool:
        """递归删除 projects 根目录内的指定目录，不存在时返回 False。"""
        path = cls._resolve(*parts)
        root = cls._get_root().resolve()
        if path == root:
            raise PathEscapeError("拒绝删除 projects 根目录")
        if not path.exists():
            return False
        if not path.is_dir():
            raise NotADirectoryError(path)
        shutil.rmtree(path)
        return True

    @classmethod
    def projects_root(cls) -> Path:
        return cls._get_root()

    @classmethod
    def list_subdirs(cls, *parts: str) -> list[str]:
        """列出子目录名列表。"""
        path = cls._resolve(*parts)
        if not path.exists():
            return []
        return sorted(
            d.name for d in path.iterdir() if d.is_dir()
        )
