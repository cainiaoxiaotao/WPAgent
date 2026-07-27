"""数据下载工具 — 以 DownloadRun 管理后台下载生命周期。

工具:
  download_wrf_input      — 提交 WRF 输入数据下载，返回 download_run_id
  check_download_progress — 查询 DownloadRun 进度
  list_download_runs      — 列出当前 SimulationCase 下的下载记录
"""

from __future__ import annotations

import json
from typing import Any

from agno.tools import tool

from agent.output import get_readable_log_path, info, log_tool
from agent.records.download_records import (
    create_download_run,
    get_download_run,
    list_download_runs,
    sync_download_run_from_service,
)


# 将 Python 对象编码为工具调用返回的 JSON 字符串。
def _json_response(payload: dict[str, Any]) -> str:
    return json.dumps(payload, ensure_ascii=False)


# 返回统一格式的错误 JSON。
def _error(exc: Exception) -> str:
    return _json_response({
        "status": "error",
        "error": str(exc),
        "error_type": exc.__class__.__name__,
    })


# 检查 DownloadRun 归属所需的生命周期 ID 是否齐全。
def _require_lifecycle_ids(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> None:
    missing = [
        name
        for name, value in (
            ("project_id", project_id),
            ("conversation_id", conversation_id),
            ("simulation_case_id", simulation_case_id),
        )
        if not value
    ]
    if missing:
        raise ValueError(
            "下载工具需要明确的生命周期归属，缺少: " + ", ".join(missing)
        )


# 解析 LLM 传入的 params_json。
def _parse_params(params_json: str) -> dict[str, Any]:
    try:
        return json.loads(params_json) if params_json else {}
    except json.JSONDecodeError as exc:
        raise ValueError(
            "params_json 解析失败: "
            f"{exc}。格式示例: "
            '{"date": "20260522-20260524", "bbox": [15, 85, 45, 125]}'
        ) from exc


# 根据 DownloadRun 元数据找到底层 ERA5 服务的任务 ID。
def _service_task_id(download_run) -> str:
    value = download_run.metadata.get("service_task_id")
    return value if isinstance(value, str) else ""


# 从底层 ERA5 服务同步单个 DownloadRun；没有内部任务 ID 时原样返回。
def _sync_download_run(project_id: str, conversation_id: str, simulation_case_id: str, download_run):
    from app.functions.era5_download_service import check_progress

    service_task_id = _service_task_id(download_run)
    if not service_task_id:
        return download_run, None
    service_status = check_progress(service_task_id)
    updated = sync_download_run_from_service(
        project_id,
        conversation_id,
        simulation_case_id,
        download_run.download_run_id,
        service_status,
    )
    return updated or download_run, service_status


@tool(name="download_wrf_input", show_result=True)
@log_tool("提交数据下载")
def _handle_download_wrf_input(
    source_id: str,
    params_json: str = "",
    project_id: str = "",
    conversation_id: str = "",
    simulation_case_id: str = "",
    workflow_step_id: str = "",
    download_run_id: str = "",
) -> str:
    """提交 WRF 输入数据下载任务，并创建 DownloadRun。

    Args:
        source_id: 数据源 ID，当前支持 "era5"。
        params_json: JSON 字符串，包含 date、bbox、output_dir 等下载参数。
        project_id: 所属 Project ID。
        conversation_id: 所属 Conversation ID。
        simulation_case_id: 所属 SimulationCase ID。
        workflow_step_id: 触发本次下载的 WorkflowStep ID，可为空。
        download_run_id: 可选 DownloadRun ID；留空自动生成。
    """
    # info("[tool calling]: download_wrf_input")
    try:
        from app.functions.era5_download_service import submit_download

        _require_lifecycle_ids(project_id, conversation_id, simulation_case_id)
        if source_id not in {"era5"}:
            raise ValueError(f"不支持的 source_id: {source_id}。当前支持: era5")

        params = _parse_params(params_json)
        if "date" not in params:
            raise ValueError("缺少必填参数 date，格式如 '20260522' 或 '20260522-20260524'")

        service_result = submit_download(
            params,
            progress_log_path=get_readable_log_path(),
        )
        download_run = create_download_run(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id=workflow_step_id or None,
            download_run_id=download_run_id or None,
            source_type="api",
            source={
                "provider": source_id,
                "params": params,
            },
            description=f"{source_id} WRF 输入数据下载。",
            service_result=service_result,
        )

        return _json_response({
            "status": download_run.lifecycle_status,
            "download_run_id": download_run.download_run_id,
            "project_id": project_id,
            "conversation_id": conversation_id,
            "simulation_case_id": simulation_case_id,
            "workflow_step_id": workflow_step_id or None,
            "download_run": download_run.to_dict(),
            "service_status": service_result.get("status"),
            "message": service_result.get("message", ""),
            "output_dir": service_result.get("output_dir"),
            "hint": "后续使用 check_download_progress(download_run_id=...) 查询进度。",
        })
    except Exception as exc:
        return _error(exc)


@tool(name="check_download_progress", show_result=True)
@log_tool("查询下载进度")
def _handle_check_download_progress(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    download_run_id: str = "",
) -> str:
    """查询一个或全部 DownloadRun 的进度。

    Args:
        project_id: 所属 Project ID。
        conversation_id: 所属 Conversation ID。
        simulation_case_id: 所属 SimulationCase ID。
        download_run_id: DownloadRun ID；为空时返回当前 SimulationCase 下全部下载记录。
    """
    # info("[tool calling]: check_download_progress")
    try:
        _require_lifecycle_ids(project_id, conversation_id, simulation_case_id)
        if not download_run_id:
            runs = [
                _sync_download_run(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    run,
                )[0]
                for run in list_download_runs(project_id, conversation_id, simulation_case_id)
            ]
            return _json_response({
                "status": "ok",
                "count": len(runs),
                "download_runs": [run.to_dict() for run in runs],
            })

        download_run = get_download_run(
            project_id,
            conversation_id,
            simulation_case_id,
            download_run_id,
        )
        if download_run is None:
            return _json_response({
                "status": "not_found",
                "message": f"DownloadRun 不存在: {download_run_id}",
                "download_run_id": download_run_id,
            })

        download_run, service_status = _sync_download_run(
            project_id,
            conversation_id,
            simulation_case_id,
            download_run,
        )

        return _json_response({
            "status": "ok",
            "download_run_id": download_run_id,
            "download_run": download_run.to_dict(),
            "service_status": service_status,
        })
    except Exception as exc:
        return _error(exc)


@tool(name="list_download_runs", show_result=True)
@log_tool("列出下载记录")
def _handle_list_download_runs(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> str:
    """列出当前 SimulationCase 下所有 DownloadRun。"""
    # info("[tool calling]: list_download_runs")
    try:
        _require_lifecycle_ids(project_id, conversation_id, simulation_case_id)
        runs = [
            _sync_download_run(
                project_id,
                conversation_id,
                simulation_case_id,
                run,
            )[0]
            for run in list_download_runs(project_id, conversation_id, simulation_case_id)
        ]
        return _json_response({
            "status": "ok",
            "count": len(runs),
            "download_runs": [run.to_dict() for run in runs],
        })
    except Exception as exc:
        return _error(exc)


# ── 导出 ──────────────────────────────────────────────────────────────

DOWNLOAD_TOOLS = [
    _handle_download_wrf_input,
    _handle_check_download_progress,
    _handle_list_download_runs,
]
