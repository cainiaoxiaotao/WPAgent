"""DownloadRun record helpers used by download tools."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from secrets import token_hex
from typing import Any

from app.common.download_run import DownloadRunManager
from app.common.external_ref import ExternalRefManager
from app.common.models import DownloadRun
from agent.records.simulation_records import register_artifact


# 生成当前时间字符串，写入 started_at 或 completed_at。
def _now() -> str:
    return datetime.now().isoformat()


# 生成精确到秒的时间字符串，用于统一生成带时间的 ID。
def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


# 生成一个短随机串，让同一天内创建的 ID 不容易重复。
def _short_random() -> str:
    return token_hex(3)


# 按统一规则生成 ID，格式为 {prefix}_{yyyymmdd_HHMMSS}_{short_random}。
def _new_id(prefix: str) -> str:
    return f"{prefix}_{_timestamp()}_{_short_random()}"


# 生成一个 DownloadRun ID。
def new_download_run_id() -> str:
    return _new_id("drun")


# 生成一个 ExternalRef ID。
def new_external_ref_id() -> str:
    return _new_id("eref")


# 把底层下载服务状态映射成 DownloadRun 生命周期状态。
def lifecycle_status_from_service_status(service_status: str) -> str:
    if service_status in {"pending", "running", "failed", "completed"}:
        return service_status
    if service_status == "skipped":
        return "completed"
    if service_status in {"not_found", "error"}:
        return "failed"
    return "pending"


# 创建一个 ExternalRef，用来记录底层下载服务自己的任务 ID。
def create_download_external_ref(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    *,
    external_id: str,
    uri: str = "",
    metadata: dict[str, Any] | None = None,
) -> str:
    external_ref = ExternalRefManager.create_external_ref(
        project_id,
        conversation_id,
        simulation_case_id,
        new_external_ref_id(),
        metadata=metadata,
        ref_type="download_order",
        provider="era5_download_service",
        external_id=external_id,
        uri=uri or None,
        description="ERA5 后台下载服务任务引用。",
    )
    return external_ref.external_ref_id


# 创建 DownloadRun 记录，并把底层服务返回结果写入 metadata。
def create_download_run(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    *,
    workflow_step_id: str | None = None,
    download_run_id: str | None = None,
    source_type: str = "api",
    source: dict[str, Any] | None = None,
    description: str = "",
    service_result: dict[str, Any] | None = None,
) -> DownloadRun:
    service_result = service_result or {}
    service_status = str(service_result.get("status", "pending"))
    lifecycle_status = lifecycle_status_from_service_status(service_status)
    service_task_id = service_result.get("job_id")
    job_dir = str(service_result.get("job_dir", "") or "")

    external_ref_ids: list[str] = []
    if isinstance(service_task_id, str) and service_task_id:
        external_ref_ids.append(
            create_download_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                external_id=service_task_id,
                uri=job_dir,
                metadata={"service_result": service_result},
            )
        )

    now = _now()
    # 下载服务报告完成时，先以 pending 保存记录并核实真实产物；只有产物成功
    # 登记为 Artifact 后，DownloadRun 才能进入 completed。
    stored_status = "pending" if lifecycle_status == "completed" else lifecycle_status
    download_run = DownloadRunManager.create_download_run(
        project_id,
        conversation_id,
        simulation_case_id,
        download_run_id or new_download_run_id(),
        metadata={
            "service_task_id": service_task_id,
            "service_result": service_result,
            "service_status": service_status,
        },
        workflow_step_id=workflow_step_id,
        source_type=source_type,
        source=source or {},
        description=description,
        lifecycle_status=stored_status,
        external_ref_ids=external_ref_ids,
        started_at=now if stored_status == "running" else None,
        completed_at=now if stored_status == "failed" else None,
    )
    if lifecycle_status == "completed":
        download_run = _ensure_download_output_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            download_run,
            service_result,
        )
        target_status = "completed" if download_run.output_artifact_ids else "failed"
        download_run = DownloadRunManager.update_download_run(
            project_id,
            conversation_id,
            simulation_case_id,
            download_run.download_run_id,
            {
                "lifecycle_status": target_status,
                "completed_at": now,
                "metadata": {
                    "output_validation": (
                        "artifact_registered"
                        if target_status == "completed"
                        else "completed_service_without_local_output"
                    )
                },
            },
        ) or download_run
    return download_run


# 从下载服务结果中找到真实输出目录。
def _download_output_dir(
    download_run: DownloadRun,
    service_status: dict[str, Any],
) -> str:
    """兼容提交结果和进度结果的结构，返回下载产物目录。"""
    candidates = (
        service_status.get("output_dir"),
        (service_status.get("params") or {}).get("output_dir")
        if isinstance(service_status.get("params"), dict)
        else None,
        (download_run.metadata.get("service_result") or {}).get("output_dir")
        if isinstance(download_run.metadata.get("service_result"), dict)
        else None,
        (download_run.source.get("params") or {}).get("output_dir")
        if isinstance(download_run.source.get("params"), dict)
        else None,
    )
    for candidate in candidates:
        if isinstance(candidate, str) and candidate.strip():
            return candidate
    return ""


# 下载完成后登记输出 Artifact，并回写 DownloadRun.output_artifact_ids。
def _ensure_download_output_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    download_run: DownloadRun,
    service_status: dict[str, Any],
) -> DownloadRun:
    """幂等登记下载目录；重复查询进度不会创建重复 Artifact。"""
    if download_run.output_artifact_ids:
        return download_run
    output_dir = _download_output_dir(download_run, service_status)
    if not output_dir:
        return download_run
    output_path = Path(output_dir)
    if not output_path.is_dir():
        return download_run
    file_count = sum(1 for path in output_path.rglob("*") if path.is_file())
    if file_count == 0:
        return download_run

    artifact = register_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        name=f"ERA5 input for {download_run.download_run_id}",
        description="DownloadRun 完成后得到的 ERA5 WRF 输入数据目录。",
        artifact_type="era5_input",
        workflow_step_id=download_run.workflow_step_id,
        locations=[{"kind": "local_directory", "path": str(output_path)}],
        lifecycle_status="available",
        source={"download_run_id": download_run.download_run_id},
        metadata={
            "file_count": file_count,
            "service_status": service_status.get("status"),
        },
    )
    updated = DownloadRunManager.update_download_run(
        project_id,
        conversation_id,
        simulation_case_id,
        download_run.download_run_id,
        {"output_artifact_ids": [artifact.artifact_id]},
    )
    return updated or download_run


# 读取 DownloadRun 记录。
def get_download_run(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    download_run_id: str,
) -> DownloadRun | None:
    return DownloadRunManager.get_download_run(
        project_id,
        conversation_id,
        simulation_case_id,
        download_run_id,
    )


# 列出当前 SimulationCase 下的所有 DownloadRun 记录。
def list_download_runs(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> list[DownloadRun]:
    return [
        run
        for download_run_id in DownloadRunManager.list_download_runs(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        if (
            run := DownloadRunManager.get_download_run(
                project_id,
                conversation_id,
                simulation_case_id,
                download_run_id,
            )
        )
        is not None
    ]


# 用底层服务状态同步 DownloadRun 记录。
def sync_download_run_from_service(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    download_run_id: str,
    service_status: dict[str, Any],
) -> DownloadRun | None:
    current = DownloadRunManager.get_download_run(
        project_id,
        conversation_id,
        simulation_case_id,
        download_run_id,
    )
    if current is None:
        return None
    if current.lifecycle_status in {"completed", "failed"}:
        return current
    lifecycle_status = lifecycle_status_from_service_status(
        str(service_status.get("status", "pending"))
    )
    # 先登记真实下载目录，再决定 completed/failed，避免出现“任务完成但没有产物”。
    if lifecycle_status == "completed":
        current = _ensure_download_output_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            current,
            service_status,
        )
        lifecycle_status = (
            "completed" if current.output_artifact_ids else "failed"
        )

    updates: dict[str, Any] = {
        "lifecycle_status": lifecycle_status,
        "metadata": {
            "service_status": service_status.get("status"),
            "service_progress": service_status.get("progress", {}),
            "service_message": service_status.get("message", ""),
            "latest_service_status": service_status,
            "output_validation": (
                "artifact_registered"
                if current.output_artifact_ids
                else "completed_service_without_local_output"
            )
            if str(service_status.get("status", "")) in {"completed", "skipped"}
            else "not_required",
        },
    }
    if lifecycle_status == "running":
        updates["started_at"] = _now()
    if lifecycle_status in {"completed", "failed"}:
        updates["completed_at"] = _now()
    updated = DownloadRunManager.update_download_run(
        project_id,
        conversation_id,
        simulation_case_id,
        download_run_id,
        updates,
    )
    return updated
