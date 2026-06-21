"""数据源 Handler 接口定义。

每个数据源类型实现一个 Handler，通过 fetch() 方法拉取数据到目标目录。
Handler 由注册表根据 source config 中的 handler 字段自动路由。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class FetchResult:
    """fetch() 的标准返回格式。"""
    status: str  # "succeeded" / "failed"
    files: list[str] = field(default_factory=list)
    message: str = ""
    data: dict[str, Any] = field(default_factory=dict)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def succeeded(cls, message: str = "", files: list[str] | None = None,
                  data: dict | None = None) -> "FetchResult":
        return cls(status="succeeded", message=message,
                   files=files or [], data=data or {})

    @classmethod
    def failed(cls, message: str = "", errors: list[str] | None = None) -> "FetchResult":
        return cls(status="failed", message=message, errors=errors or [])


class DataSourceHandler(ABC):
    """数据源 Handler 基类。每个数据源类型实现自己的 fetch 逻辑。"""

    @abstractmethod
    def fetch(self, source_config: dict, params: dict, target_dir: str) -> FetchResult:
        """获取数据并输出到 target_dir。

        Args:
            source_config: 源在注册表中的完整配置 dict（含 id/name/capabilities/parameters 等）
            params: 用户传入的实际参数（如 bbox、year 等），会与 source_config 的
                    parameters 默认值合并
            target_dir: 输出目录（已创建）

        Returns:
            FetchResult: 包含状态、产出文件列表、元数据
        """
        ...
