"""RemoteManager — 远程作业引用管理（接口层，不执行真实 SSH）。"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from app.common.models import RemoteJobRef


class RemoteManager:
    """远程作业引用管理。

    本阶段只定义接口，不调用真实远程服务器。
    build_remote_job_ref 和 validate_remote_ref 仅做结构化数据操作。
    """

    @classmethod
    def build_remote_job_ref(
        cls,
        remote_id: str,
        ssh_alias: str,
        remote_dir: str,
        status: str = "pending",
    ) -> RemoteJobRef:
        """构建一个 RemoteJobRef。"""
        return RemoteJobRef(
            remote_id=remote_id,
            ssh_alias=ssh_alias,
            remote_dir=remote_dir,
            status=status,
        )

    @classmethod
    def validate_remote_ref(cls, ref: RemoteJobRef) -> dict[str, Any]:
        """校验 RemoteJobRef 字段完整性（不连接远程）。"""
        errors: list[str] = []
        if not ref.remote_id:
            errors.append("remote_id is required")
        if not ref.ssh_alias:
            errors.append("ssh_alias is required")
        if not ref.remote_dir:
            errors.append("remote_dir is required")

        return {
            "valid": len(errors) == 0,
            "errors": errors,
        }

    @classmethod
    def serialize_remote_ref(cls, ref: RemoteJobRef) -> dict[str, Any]:
        """将 RemoteJobRef 序列化为可持久化的字典。"""
        return ref.to_dict()

    @classmethod
    def deserialize_remote_ref(cls, data: dict[str, Any]) -> RemoteJobRef:
        """从字典反序列化为 RemoteJobRef。"""
        return RemoteJobRef.from_dict(data)
