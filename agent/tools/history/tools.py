"""执行历史查询工具 — Trace 列表和详情检索。

允许 AI 查询过去的 Agent 运行记录（用户输入、工具调用输入/输出、产物等）。
"""

from __future__ import annotations

from agent.output import info
import json

from agno.tools import tool


@tool(name="list_traces", show_result=True)
def _handle_list_traces(
    project_id: str = "",
    conversation_id: str = "",
    limit: int = 20,
) -> str:
    """列出新生命周期中的 AgentRun Trace 摘要。

    包括 run_id、状态、用户输入摘要、工具调用次数、时间等。

    Args:
        project_id: 项目 ID，为空则列出所有项目
        limit: 最多返回条数（默认 20）
    """
    # info("[tool calling]: list_traces")
    from agent.services.trace_service import list_agent_runs
    from app.common.conversation import ConversationManager
    from app.common.project import ProjectManager

    traces: list[dict] = []
    project_ids = [project_id] if project_id else ProjectManager.list_projects()
    for resolved_project_id in project_ids:
        conversation_ids = (
            [conversation_id]
            if conversation_id
            else ConversationManager.list_conversations(resolved_project_id)
        )
        for resolved_conversation_id in conversation_ids:
            for agent_run in list_agent_runs(resolved_project_id, resolved_conversation_id):
                traces.append({
                    "project_id": resolved_project_id,
                    "conversation_id": resolved_conversation_id,
                    "agent_run_id": agent_run.get("agent_run_id"),
                    "trace_id": agent_run.get("trace_id"),
                    "status": agent_run.get("lifecycle_status") or agent_run.get("status"),
                    "created_at": agent_run.get("created_at"),
                    "finished_at": agent_run.get("completed_at"),
                    "simulation_case_id": agent_run.get("simulation_case_id"),
                    "workflow_step_id": agent_run.get("workflow_step_id"),
                    "result_summary": agent_run.get("result_summary", ""),
                })
    traces.sort(key=lambda item: item.get("created_at") or "", reverse=True)
    traces = traces[:max(1, int(limit))]
    return json.dumps({"count": len(traces), "traces": traces}, ensure_ascii=False)


@tool(name="query_trace", show_result=True)
def _handle_query_trace(
    project_id: str,
    conversation_id: str,
    agent_run_id: str,
) -> str:
    """查询某次 AgentRun 的完整 Trace 详情。

    包括用户输入、最终回复、每一步工具调用的输入/输出、
    运行中的事件序列、产生的产物列表。

    Args:
        project_id: 项目 ID
        conversation_id: Conversation ID
        agent_run_id: AgentRun ID（从 list_traces 获取）
    """
    # info("[tool calling]: query_trace")
    from agent.services.trace_service import get_agent_run_trace

    try:
        trace = get_agent_run_trace(project_id, conversation_id, agent_run_id)
    except KeyError:
        return json.dumps({"error": "Trace 不存在"}, ensure_ascii=False)
    return json.dumps(trace, ensure_ascii=False, default=str)


HISTORY_TOOLS = [
    _handle_list_traces,
    _handle_query_trace,
]
