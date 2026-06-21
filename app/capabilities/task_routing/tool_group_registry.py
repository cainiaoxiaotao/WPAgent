"""ToolGroupRegistry — Router 输出 tool group 的只读注册表。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


class ToolGroupRegistryError(ValueError):
    """Tool group 注册表错误。"""


@dataclass
class ToolGroup:
    """工具分组元数据。"""

    name: str
    description: str = ""
    metadata: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "metadata": self.metadata or {},
        }


class ToolGroupRegistry:
    """读取和校验 config/tool_groups.yaml。"""

    def __init__(self, config_path: str | Path | None = None) -> None:
        if config_path is None:
            config_path = Path(__file__).parent / "config" / "tool_groups.yaml"
        self.config_path = Path(config_path).resolve()
        self._groups = self._load_groups()

    def _load_groups(self) -> dict[str, ToolGroup]:
        with open(self.config_path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
        raw_groups = raw.get("tool_groups", {})
        groups: dict[str, ToolGroup] = {}
        for name, config in raw_groups.items():
            groups[name] = ToolGroup(
                name=name,
                description=config.get("description", ""),
                metadata={
                    key: value
                    for key, value in config.items()
                    if key != "description"
                },
            )
        return groups

    def list_group_names(self) -> list[str]:
        """列出所有 tool group 名称。"""
        return sorted(self._groups)

    def list_groups(self) -> list[ToolGroup]:
        """列出所有 tool group。"""
        return [self._groups[name] for name in self.list_group_names()]

    def get_group(self, group_name: str) -> ToolGroup | None:
        """获取单个 tool group。"""
        return self._groups.get(group_name)

    def validate_groups(self, group_names: list[str]) -> dict[str, Any]:
        """校验一组 Router 输出的 tool group 名称。"""
        known = set(self._groups)
        unknown = [name for name in group_names if name not in known]
        return {
            "valid": not unknown,
            "unknown_groups": unknown,
            "known_groups": self.list_group_names(),
        }

    def select_groups(self, group_names: list[str]) -> list[ToolGroup]:
        """按输入顺序返回 tool group，遇到未知分组则抛错。"""
        validation = self.validate_groups(group_names)
        if not validation["valid"]:
            raise ToolGroupRegistryError(
                f"未知 tool group: {', '.join(validation['unknown_groups'])}"
            )
        return [self._groups[name] for name in group_names]
