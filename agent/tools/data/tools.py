"""数据源工具 — 检查气象数据可用性、上传到远程服务器。"""

from __future__ import annotations

from agent.output import info
import json

from agno.tools import tool
from agent.output import log_tool


@tool(name="check_data_source", show_result=True)
@log_tool("检查数据源")
def _handle_check_data_source(data_type: str = "ERA5") -> str:
    """检查气象数据源是否可用。
    自动检查远程服务器 → 检查本地路径 → 返回状态。
    如果数据缺失会提示如何下载。
    在运行 WRF 之前建议先调用此工具确认数据就绪。

    Args:
        data_type: 数据类型，默认 "ERA5"
    """
    # info("[tool calling]: check_data_source")
    from app.functions.provider_data import check_data_source

    result = check_data_source(data_type)
    return json.dumps(result, ensure_ascii=False)


@tool(name="upload_data", show_result=True)
@log_tool("上传数据")
def _handle_upload_data(
    data_type: str = "ERA5",
    file_names: list[str] | None = None,
) -> str:
    """将本地气象数据上传到远程服务器。
    当 check_data_source 返回 action_needed="upload" 时调用此工具。

    Args:
        data_type: 数据类型，默认 "ERA5"
        file_names: 仅上传这些不带目录的文件名；应选择覆盖当前模拟时段的文件。
    """
    # info("[tool calling]: upload_data")
    from app.functions.provider_data import upload_to_remote

    result = upload_to_remote(data_type, file_names=file_names)
    return json.dumps(result, ensure_ascii=False)


DATA_TOOLS = [
    _handle_check_data_source,
    _handle_upload_data,
]
