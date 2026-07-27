"""Runtime 工具结果后处理测试。"""

from __future__ import annotations

import json

from agent.runtime_core.tool_results import postprocess_tool_result


def test_postprocess_tool_result_accepts_structured_errors():
    """结构化 errors 列表不能让错误分析阶段崩溃。"""
    debug_messages: list[str] = []
    result = {
        "status": "failed",
        "valid": False,
        "errors": [
            {"category": "syntax", "message": "start 时间缺失。"},
            {"category": "domain", "message": "d04 网格不满足嵌套约束。"},
        ],
    }

    processed = postprocess_tool_result(
        tool_name="validate_namelist_config",
        result_str=json.dumps(result, ensure_ascii=False),
        tool_input={},
        debug_log=debug_messages.append,
    )

    assert json.loads(processed)["errors"][0]["message"] == "start 时间缺失。"
    assert debug_messages == []
