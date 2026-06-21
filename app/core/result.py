from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel

from app.core.errors import ServiceError

StatusType = Literal["succeeded", "failed", "running", "skipped"]


class ServiceResult(BaseModel):
    status: StatusType
    message: str = ""
    data: dict[str, Any] = {}
    artifacts: list[str] = []
    logs: list[str] = []
    error: ServiceError | None = None

    @classmethod
    def succeeded(
        cls,
        message: str = "",
        data: dict[str, Any] | None = None,
        artifacts: list[str] | None = None,
        logs: list[str] | None = None,
    ) -> "ServiceResult":
        return cls(
            status="succeeded",
            message=message,
            data=data or {},
            artifacts=artifacts or [],
            logs=logs or [],
        )

    @classmethod
    def failed(
        cls,
        error: ServiceError,
        message: str = "",
        data: dict[str, Any] | None = None,
        artifacts: list[str] | None = None,
        logs: list[str] | None = None,
    ) -> "ServiceResult":
        return cls(
            status="failed",
            message=message or error.message,
            error=error,
            data=data or {},
            artifacts=artifacts or [],
            logs=logs or [],
        )

    @classmethod
    def running(cls, message: str = "", logs: list[str] | None = None) -> "ServiceResult":
        return cls(status="running", message=message, logs=logs or [])

    @classmethod
    def skipped(cls, message: str = "") -> "ServiceResult":
        return cls(status="skipped", message=message)
