"""数据下载工具 — 后台提交 ERA5/GFS 下载，不阻塞 agent。

工具:
  download_wrf_input     — 提交下载请求，立即返回 job_id
  check_download_progress — 查询下载进度
  list_download_jobs     — 列出所有下载任务
"""

from __future__ import annotations

import json

from agno.tools import tool
from agent.output import log_tool


@tool(name="download_wrf_input", show_result=True)
@log_tool("提交数据下载")
def _handle_download_wrf_input(
    source_id: str,
    params_json: str = "",
) -> str:
    """提交 WRF 输入数据（ERA5/GFS）下载任务，立即返回不阻塞。

    CDS 官方服务器处理请求可能耗时 10-30 分钟。
    此工具在后台启动独立子进程下载，agent 可继续其他工作，
    之后用 check_download_progress 查询进度。

    Args:
        source_id: 数据源 ID，当前支持 "era5"
        params_json: JSON 字符串，包含:
            {
                "date": "20260522" 或 "20260522-20260524",  # 必填
                "bbox": [lat_min, lon_min, lat_max, lon_max],  # 可选，默认中国区域
                "output_dir": "/path"  # 可选，默认 data/sources/wrf_input/
            }
            示例: '{"date": "20260522-20260524", "bbox": [15, 85, 45, 125]}'
    """
    from app.functions.era5_download_service import submit_download

    if source_id not in ("era5",):
        return json.dumps({
            "status": "failed",
            "message": f"不支持的 source_id: {source_id}。当前支持: era5",
        }, ensure_ascii=False)

    # 解析 params_json
    try:
        params = json.loads(params_json) if params_json else {}
    except json.JSONDecodeError as e:
        return json.dumps({
            "status": "failed",
            "message": f"params_json 解析失败: {e}",
            "hint": '格式: {"date": "20260522-20260524", "bbox": [15, 85, 45, 125]}',
        }, ensure_ascii=False)

    if "date" not in params:
        return json.dumps({
            "status": "failed",
            "message": "缺少必填参数 date，格式如 '20260522' 或 '20260522-20260524'",
        }, ensure_ascii=False)

    result = submit_download(params)
    return json.dumps(result, ensure_ascii=False)


@tool(name="check_download_progress", show_result=True)
@log_tool("查询下载进度")
def _handle_check_download_progress(job_id: str = "") -> str:
    """查询后台下载任务的进度。

    在调用 download_wrf_input 提交下载后，用此工具检查状态。
    状态包括: pending → running → completed | failed

    也可以不传 job_id，返回所有下载任务的状态。

    Args:
        job_id: 下载任务 ID（不传则返回所有任务状态）
    """
    from app.functions.era5_download_service import check_progress, list_jobs

    if not job_id:
        jobs = list_jobs()
        return json.dumps({
            "status": "ok",
            "message": f"共有 {len(jobs)} 个下载任务",
            "jobs": jobs,
        }, ensure_ascii=False)

    result = check_progress(job_id)
    return json.dumps(result, ensure_ascii=False)


@tool(name="list_download_jobs", show_result=True)
@log_tool("列出下载任务")
def _handle_list_download_jobs() -> str:
    """列出所有 ERA5 下载任务（含已完成和失败的）。

    返回每个任务的 job_id、状态、进度和创建时间。
    """
    from app.functions.era5_download_service import list_jobs

    jobs = list_jobs()
    return json.dumps({
        "status": "ok",
        "count": len(jobs),
        "jobs": jobs,
    }, ensure_ascii=False)


# ── 导出 ──────────────────────────────────────────────────────────────

DOWNLOAD_TOOLS = [
    _handle_download_wrf_input,
    _handle_check_download_progress,
    _handle_list_download_jobs,
]
