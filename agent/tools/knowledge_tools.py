"""知识库工具 — 查询和写入知识库。

知识库路径: KNOWLEDGE_DIR 环境变量，默认使用 V4/knowledge/
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool

# 知识库根目录
KNOWLEDGE_DIR = Path(os.environ.get(
    "KNOWLEDGE_DIR",
    Path(__file__).resolve().parent.parent.parent / "knowledge",
))


def _resolve_path(topic: str) -> Path:
    """将 topic（如 physics/bl_pbl_physics）解析为文件路径。"""
    # 安全校验：防止目录穿越
    clean = topic.replace("..", "").lstrip("/").rstrip("/")
    return KNOWLEDGE_DIR / f"{clean}.md"


def _get_knowledge_index() -> dict:
    """扫描知识库，返回所有可用知识文件的索引。"""
    if not KNOWLEDGE_DIR.exists():
        return {"topics": [], "knowledge_dir": str(KNOWLEDGE_DIR)}

    topics = []
    for f in sorted(KNOWLEDGE_DIR.rglob("*.md")):
        rel = f.relative_to(KNOWLEDGE_DIR)
        topic = str(rel.with_suffix(""))
        topics.append({
            "topic": topic,
            "file": str(rel),
            "size": f.stat().st_size,
        })
    return {"topics": topics, "knowledge_dir": str(KNOWLEDGE_DIR)}


# ── 工具 1. 查询知识 ───────────────────────────────────────────────────

QUERY_KNOWLEDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "topic": {
            "type": "string",
            "description": "知识主题，如 physics/bl_pbl_physics、troubleshooting/d04_corrupted",
        },
    },
    "required": ["topic"],
}


@tool(name="query_knowledge", show_result=True)
@log_tool("查询知识库")
def _handle_query_knowledge(topic: str) -> str:
    """查询知识库，获取特定主题的详细知识。比如查询物理方案、参数说明、错误诊断流程。"""
    path = _resolve_path(topic)
    if not path.exists():
        # 尝试找最匹配的
        index = _get_knowledge_index()
        return json.dumps({
            "found": False,
            "topic": topic,
            "error": f"未找到 '{topic}' 的相关知识",
            "available_topics": [t["topic"] for t in index.get("topics", [])[:30]],
        }, ensure_ascii=False)

    content = path.read_text(encoding="utf-8")
    return json.dumps({
        "found": True,
        "topic": topic,
        "content": content,
        "source": str(path),
    }, ensure_ascii=False)


# ── 工具 2. 搜索知识库 ────────────────────────────────────────────────

SEARCH_KNOWLEDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "keyword": {
            "type": "string",
            "description": "搜索关键词",
        },
    },
    "required": ["keyword"],
}


@tool(name="search_knowledge", show_result=True)
@log_tool("搜索知识库")
def _handle_search_knowledge(keyword: str) -> str:
    """搜索知识库中所有包含关键词的文件和内容。"""
    if not KNOWLEDGE_DIR.exists():
        return json.dumps({"results": [], "knowledge_dir": str(KNOWLEDGE_DIR)})

    results = []
    for f in sorted(KNOWLEDGE_DIR.rglob("*.md")):
        content = f.read_text(encoding="utf-8", errors="replace")
        if keyword.lower() in content.lower():
            rel = f.relative_to(KNOWLEDGE_DIR)
            # 提取包含关键词的上下文行
            lines = content.split("\n")
            matches = []
            for i, line in enumerate(lines):
                if keyword.lower() in line.lower():
                    start = max(0, i - 1)
                    end = min(len(lines), i + 2)
                    matches.append({
                        "line": i + 1,
                        "context": "\n".join(lines[start:end]).strip(),
                    })
            results.append({
                "file": str(rel),
                "matches": matches[:5],  # 最多 5 处
            })

    return json.dumps({
        "keyword": keyword,
        "match_count": len(results),
        "results": results[:10],  # 最多 10 个文件
    }, ensure_ascii=False)


# ── 工具 3. 写入经验 ───────────────────────────────────────────────────

WRITE_EXPERIENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {
            "type": "string",
            "description": "经验标题，如 'd04 损坏修复方案'",
        },
        "content": {
            "type": "string",
            "description": "经验内容，包括问题现象、原因、解决方案、结果",
        },
        "tags": {
            "type": "array",
            "items": {"type": "string"},
            "description": "标签，如 ['d04', 'MPI', '文件损坏']",
        },
        "conditions_json": {
            "type": "string",
            "description": "候选经验适用条件 JSON，例如 {\"max_dom\":4,\"inner_dx_m\":1000}",
        },
        "recommended_params_json": {
            "type": "string",
            "description": "候选经验建议参数 JSON，例如 {\"time_step\":54}",
        },
        "evidence": {
            "type": "array",
            "items": {"type": "string"},
            "description": "证据 Trace ID 或文件路径。留空时自动关联当前 Trace。",
        },
    },
    "required": ["title", "content"],
}


@tool(name="write_experience", show_result=True)
@log_tool("写入经验")
def _handle_write_experience(
    title: str,
    content: str,
    tags: list[str] | None = None,
    conditions_json: str = "",
    recommended_params_json: str = "",
    evidence: list[str] | None = None,
) -> str:
    """保存人类可读经验，并创建等待评测的结构化候选。

    候选经验不会自动影响后续配置。只有通过回归评测并由受控接口发布为
    Skill 后，generate_namelist 才会自动采用。
    """
    exp_dir = KNOWLEDGE_DIR / "experience"
    exp_dir.mkdir(parents=True, exist_ok=True)

    # 生成文件名
    date_tag = datetime.now().strftime("%Y%m%d")
    safe_title = "".join(c for c in title if c.isalnum() or c in " _-").strip().replace(" ", "_")
    filename = f"{date_tag}_{safe_title[:50]}.md"
    filepath = exp_dir / filename

    # 写入内容
    lines = [
        f"# {title}",
        f"",
        f"**记录时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    ]
    if tags:
        lines.append(f"**标签**: {', '.join(tags)}")
    lines.append("")
    lines.append(content)

    filepath.write_text("\n".join(lines), encoding="utf-8")

    def _parse_object(raw: str) -> dict:
        if not raw:
            return {}
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except json.JSONDecodeError:
            return {}

    evidence_items = list(evidence or [])
    if not evidence_items:
        try:
            from agent.tools.wrf_tools import _TRIAL_STATE
            trace_id = _TRIAL_STATE.get("_trace_run_id", "")
            project_id = _TRIAL_STATE.get("_project_id", "default")
            if trace_id:
                evidence_items.append(f"trace:{project_id}/{trace_id}")
        except ImportError:
            pass
    evidence_items.append(str(filepath))

    from agent.evolution.skill_registry import SkillRegistry
    candidate = SkillRegistry().create_candidate(
        title=title,
        summary=content[:1000],
        conditions=_parse_object(conditions_json),
        recommended_params=_parse_object(recommended_params_json),
        evidence=evidence_items,
        tags=tags or [],
        created_by="write_experience",
    )

    return json.dumps({
        "status": "saved",
        "file": str(filepath.relative_to(KNOWLEDGE_DIR)),
        "path": str(filepath),
        "candidate_id": candidate["id"],
        "candidate_status": candidate["status"],
        "note": "候选经验需通过评测并发布后才会自动影响参数",
    }, ensure_ascii=False)


# ── 工具 4. 列出知识库索引 ─────────────────────────────────────────────

LIST_KNOWLEDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {
            "type": "string",
            "enum": ["physics", "namelist", "troubleshooting", "experience", ""],
            "description": "分类筛选，空字符串返回全部",
        },
    },
}


@tool(name="list_knowledge", show_result=True)
@log_tool("列出知识库")
def _handle_list_knowledge(category: str = "") -> str:
    """列出知识库中所有可用的主题和分类。"""
    index = _get_knowledge_index()
    topics = index.get("topics", [])

    if category:
        topics = [t for t in topics if t["topic"].startswith(category)]

    return json.dumps({
        "knowledge_dir": index["knowledge_dir"],
        "total_count": len(topics),
        "topics": topics,
    }, ensure_ascii=False)


# ── 工具 5. 用户添加知识 ─────────────────────────────────────────────────

USER_ADD_KNOWLEDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "source_type": {
            "type": "string",
            "enum": ["url", "text"],
            "description": "来源类型：url=网页链接，text=纯文本",
        },
        "source_value": {
            "type": "string",
            "description": "来源内容：URL 地址或纯文本内容",
        },
        "title": {
            "type": "string",
            "description": "知识标题（可选，留空自动从内容提取）",
        },
        "category": {
            "type": "string",
            "enum": ["namelist", "physics", "palm", "troubleshooting", "constraints", "data", "experience", ""],
            "description": "知识分类（可选，留空自动分类）",
        },
        "tags": {
            "type": "array",
            "items": {"type": "string"},
            "description": "标签（可选，留空自动提取关键词）",
        },
    },
    "required": ["source_type", "source_value"],
}


@tool(name="user_add_knowledge", show_result=True)
@log_tool("添加用户知识")
def _handle_user_add_knowledge(
    source_type: str,
    source_value: str,
    title: str = "",
    category: str = "",
    tags: list[str] | None = None,
) -> str:
    """将用户提供的知识（网页或文本）导入知识库。

    用户可能在对话中说"把这个网页加到知识库"或"记住这个信息"，
    调用此工具将其摄取、分类并存储到 knowledge/user/ 目录。
    后续 query_knowledge 和 search_knowledge 均可检索到。
    """
    try:
        from app.knowledge_ingestion import ingest, IngestRequest

        req = IngestRequest(
            source_type=source_type,
            source_value=source_value,
            title=title,
            category=category,
            tags=tags,
            author="user",
        )
        result = ingest(req)

        if result.status == "failed":
            return json.dumps({
                "status": "failed",
                "error": result.error,
            }, ensure_ascii=False)

        return json.dumps({
            "status": result.status,
            "title": result.title,
            "category": result.category,
            "tags": result.tags,
            "path": result.store_result.get("path") if result.store_result else None,
            "content_length": result.store_result.get("content_length", 0) if result.store_result else 0,
            "note": "知识已存入知识库，可通过 query_knowledge 或 search_knowledge 检索",
        }, ensure_ascii=False)

    except Exception as e:
        return json.dumps({
            "status": "failed",
            "error": f"知识摄取失败: {e}",
        }, ensure_ascii=False)


# ── 工具 6. 列出用户知识 ─────────────────────────────────────────────────

LIST_USER_KNOWLEDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "category": {
            "type": "string",
            "enum": ["namelist", "physics", "palm", "troubleshooting", "constraints", "data", "experience", "uncategorized", ""],
            "description": "分类筛选（可选，留空返回全部）",
        },
    },
}


@tool(name="list_user_knowledge", show_result=True)
@log_tool("列出用户知识")
def _handle_list_user_knowledge(category: str = "") -> str:
    """列出用户导入知识库的所有条目。"""
    try:
        from app.knowledge_ingestion.storage import list_user_knowledge

        items = list_user_knowledge(category=category)
        return json.dumps({
            "total": len(items),
            "items": items[:50],  # 最多 50 条
        }, ensure_ascii=False)
    except Exception as e:
        return json.dumps({
            "status": "failed",
            "error": str(e),
        }, ensure_ascii=False)


# ── 工具 7. 删除用户知识 ─────────────────────────────────────────────────

DELETE_USER_KNOWLEDGE_SCHEMA = {
    "type": "object",
    "properties": {
        "filename": {
            "type": "string",
            "description": "知识文件名（相对路径，如 namelist/20260617_FDDA参数.md）",
        },
    },
    "required": ["filename"],
}


@tool(name="delete_user_knowledge", show_result=True)
@log_tool("删除用户知识")
def _handle_delete_user_knowledge(filename: str) -> str:
    """删除用户导入的知识条目。"""
    try:
        from app.knowledge_ingestion.storage import delete_user_knowledge as _delete

        result = _delete(filename)
        return json.dumps(result, ensure_ascii=False)
    except Exception as e:
        return json.dumps({
            "status": "failed",
            "error": str(e),
        }, ensure_ascii=False)


# ── 导出工具列表 ──────────────────────────────────────────────────────

KNOWLEDGE_TOOLS = [
    _handle_query_knowledge,
    _handle_search_knowledge,
    _handle_write_experience,
    _handle_list_knowledge,
    _handle_user_add_knowledge,
    _handle_list_user_knowledge,
    _handle_delete_user_knowledge,
]
