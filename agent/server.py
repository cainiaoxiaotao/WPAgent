"""WPAgent V4 — FastAPI 服务器。

通过 SSE (Server-Sent Events) 将后端 AI agent 暴露为 HTTP API，
供 Tauri 桌面前端调用。

启动方式:
    python agent/server.py              # 默认 localhost:8000
    python agent/server.py --port 9000  # 自定义端口
    python main.py --server             # 通过 main.py 启动

端点:
    POST /api/jobs        创建后台 Agent Job
    GET  /api/jobs/{id}/events  订阅或重连事件流
    POST /api/jobs/{id}/cancel  显式取消 Job
    POST /api/chat        兼容旧客户端的 SSE 流式对话
    GET  /api/config      读取配置
    PUT  /api/config      写入配置
    GET  /api/health      健康检查
"""

from __future__ import annotations

import json
import logging
import os
import sys
import threading
from pathlib import Path

# ── 将项目根目录加入 Python 路径 ──────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
import uvicorn

from agent.provider.base import ToolCall
from agent.jobs import JobConflictError, JobManager, TERMINAL_STATUSES

# ── FastAPI app ───────────────────────────────────────────────────────────────

app = FastAPI(title="WPAgent API", version="3.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# ── 全局状态 ──────────────────────────────────────────────────────────────────

_agent: "WpaAgent | None" = None
"""全局 WpaAgent 实例（单例）。"""

_job_manager = JobManager(ROOT / "data" / "jobs")

_stop_event = threading.Event()
"""服务器关闭信号。"""

_init_lock = threading.Lock()
"""初始化锁，防止竞态条件。"""


# ── 工具函数 ──────────────────────────────────────────────────────────────────


def _load_config() -> dict:
    """加载 user_config.yaml。"""
    from main import load_config  # noqa: F401
    return load_config()


def _save_config(config: dict) -> None:
    """写入 user_config.yaml。"""
    import yaml
    config_path = ROOT / "config" / "user_config.yaml"
    with open(config_path, "w", encoding="utf-8") as f:
        yaml.dump(config, f, default_flow_style=False, allow_unicode=True, sort_keys=False)


def _build_event_callback(emit):
    """构造事件回调函数，将事件写入持久化 Job。"""
    def callback(event: dict):
        emit(event)
    return callback


def _build_confirm_callback(emit):
    """构造昂贵操作确认回调（服务器模式下自动拒绝）。"""
    def callback(tc: ToolCall) -> bool:
        emit({
            "type": "confirm_required",
            "data": {"tool": tc.name, "input": dict(tc.input) if tc.input else {}},
        })
        return False  # 服务器模式下默认拒绝，后续可加弹窗确认
    return callback


def _restore_project_globals(project_id: str):
    """从磁盘恢复项目状态到全局字典（_TRIAL_STATE, _PLAN_STATE）。"""
    from agent.storage import load_trial_state, load_plan_state
    from agent.tools.wrf_tools import _TRIAL_STATE
    from agent.planning.planner import _PLAN_STATE

    # 清空旧状态
    _TRIAL_STATE.clear()
    _PLAN_STATE.clear()

    # 恢复
    _TRIAL_STATE.update(load_trial_state(project_id))
    _TRIAL_STATE["_project_id"] = project_id
    _PLAN_STATE.update(load_plan_state(project_id))


def _persist_project_globals(project_id: str):
    """将全局字典持久化到磁盘。"""
    from agent.storage import save_trial_state, save_plan_state
    from agent.tools.wrf_tools import _TRIAL_STATE
    from agent.planning.planner import _PLAN_STATE

    # 排除内部键
    _trial = {k: v for k, v in _TRIAL_STATE.items() if not k.startswith("_")}
    save_trial_state(project_id, _trial)
    save_plan_state(project_id, dict(_PLAN_STATE))


def _init_agent():
    """初始化全局 WpaAgent（等同 main.py 的 setup 逻辑）。

    线程安全（通过 _init_lock 保护）。
    """
    global _agent

    if _agent is not None:
        return

    with _init_lock:
        # 双检锁
        if _agent is not None:
            return

        config = _load_config()
        ai_cfg = config.get("ai", {})
        api_key = ai_cfg.get("api_key", "") or os.environ.get("ANTHROPIC_API_KEY", "") or os.environ.get("OPENAI_API_KEY", "")

        # 收集工具
        from agent.tools.wrf_tools import WRF_TOOLS
        from agent.tools.palm_tools import PALM_TOOLS
        from agent.tools.knowledge_tools import KNOWLEDGE_TOOLS
        from agent.tools.data_tools import DATA_TOOLS
        from agent.tools.debug_tools import DEBUG_TOOLS
        from agent.tools.validation_tools import VALIDATION_TOOLS
        from agent.tools.execution_tools import EXECUTION_TOOLS
        from agent.tools.qloop_tools import QLOOP_TOOLS
        from agent.tools.data_source_tools import DATA_SOURCE_TOOLS
        from agent.tools.radar_tools import RADAR_TOOLS
        from agent.tools.obsgrid_tools import OBSGRID_TOOLS
        from agent.tools.download_tools import DOWNLOAD_TOOLS
        from agent.tools.evolution_tools import EVOLUTION_TOOLS
        from agent.tools.web_tools import WEB_TOOLS
        from agent.planning import PLANNING_TOOLS
        all_tools = WRF_TOOLS + PALM_TOOLS + KNOWLEDGE_TOOLS + DATA_TOOLS + DEBUG_TOOLS + VALIDATION_TOOLS + EXECUTION_TOOLS + PLANNING_TOOLS + QLOOP_TOOLS + DATA_SOURCE_TOOLS + RADAR_TOOLS + OBSGRID_TOOLS + DOWNLOAD_TOOLS + EVOLUTION_TOOLS + WEB_TOOLS

        # 加载 system prompt
        from main import _load_system_prompt  # noqa: F401
        system_prompt = config.get("system_prompt") or _load_system_prompt(config)

        # 抑制 agno 日志
        _init_agno_logging()

        from agent.runtime import WpaAgent
        memory_dir = str(ROOT / "data" / "memory")

        _agent = WpaAgent(
            api_key=api_key,
            model=ai_cfg.get("model", "deepseek-v4-flash"),
            base_url=ai_cfg.get("base_url", ""),
            system_prompt=system_prompt,
            tools=all_tools,
            memory_dir=memory_dir,
        )


def _init_agno_logging():
    """抑制 agno WARNING 日志。"""
    import logging
    logger = logging.getLogger("agno")
    logger.setLevel(logging.ERROR)
    for h in logger.handlers:
        h.setLevel(logging.ERROR)


# ── SSE 流式事件生成器 ──────────────────────────────────────────────────────


async def _job_sse_generator(job_id: str, after: int, request: Request):
    """Replay persisted events and then follow new events until terminal."""
    import asyncio

    cursor = max(after, 0)
    while True:
        if await request.is_disconnected():
            break
        events = _job_manager.events_since(job_id, cursor)
        for event in events:
            cursor = event["event_id"]
            yield (
                f"id: {cursor}\n"
                f"event: {event['type']}\n"
                f"data: {json.dumps(event['data'], ensure_ascii=False)}\n\n"
            )
        job = _job_manager.get_job(job_id)
        if not job:
            break
        if job["status"] in TERMINAL_STATUSES and cursor >= job.get("last_event_id", 0):
            break
        if not events:
            yield ": keepalive\n\n"
            await asyncio.sleep(0.5)


def _create_agent_job(user_input: str, project_id: str) -> dict:
    if project_id:
        _validate_artifact_id(project_id, "项目 ID")
    _init_agent()
    agent_instance = _agent

    # ── 加载 session 历史到 AI 上下文（服务器重启后保留对话记忆） ──
    if project_id:
        session = _load_session(project_id)
        if session and session.get("messages"):
            from agent.provider.base import Message
            prev = session["messages"]
            for i, m in enumerate(prev):
                role = m.get("role", "user")
                content = m.get("content", "")
                # 跳过最后一条用户消息 — run() 会重新添加
                if i == len(prev) - 1 and role == "user" and content == user_input:
                    continue
                if role not in ("user", "assistant"):
                    continue
                agent_instance._messages.append(Message(role=role, content=content))

    def runner(emit, register_cancel):
        register_cancel(agent_instance.interrupt)
        agent_instance._event_callback = _build_event_callback(emit)
        agent_instance._confirm_callback = _build_confirm_callback(emit)
        try:
            if project_id:
                _restore_project_globals(project_id)
            agent_instance.run(user_input, project_id=project_id)
        finally:
            if project_id:
                _persist_project_globals(project_id)
            agent_instance._event_callback = None
            agent_instance._confirm_callback = None

    return _job_manager.create_job(user_input, project_id, runner)


# ── API 端点 ─────────────────────────────────────────────────────────────────


@app.get("/api/health")
async def health():
    """健康检查端点。"""
    active_job = _job_manager.get_active_job()
    return {
        "status": "ok",
        "agent_ready": _agent is not None,
        "active_job_id": active_job.get("job_id") if active_job else None,
    }


@app.post("/api/chat")
async def chat(request: Request):
    """兼容旧客户端：创建 Job 后立即订阅其事件。

    请求体: {"message": "用户输入", "project_id": "项目ID"}
    响应: SSE 事件流
    """
    body = await request.json()
    user_input = body.get("message", "")
    if not user_input.strip():
        return {"error": "消息不能为空"}

    project_id = body.get("project_id", "") or body.get("session_id", "")

    try:
        job = _create_agent_job(user_input, project_id)
    except JobConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": "已有任务正在运行", "active_job_id": exc.active_job_id},
        )

    return StreamingResponse(
        _job_sse_generator(job["job_id"], 0, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/jobs")
async def create_job(request: Request):
    body = await request.json()
    user_input = str(body.get("message", "")).strip()
    if not user_input:
        raise HTTPException(status_code=400, detail="消息不能为空")
    project_id = str(body.get("project_id", "") or body.get("session_id", ""))
    try:
        job = _create_agent_job(user_input, project_id)
    except JobConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={"message": "已有任务正在运行", "active_job_id": exc.active_job_id},
        )
    return {"job": job}


@app.get("/api/jobs/{job_id}")
async def get_job(job_id: str):
    _validate_artifact_id(job_id, "Job ID")
    job = _job_manager.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="Job 不存在")
    return {"job": job}


@app.get("/api/jobs/{job_id}/events")
async def stream_job_events(job_id: str, request: Request, after: int = 0):
    _validate_artifact_id(job_id, "Job ID")
    if not _job_manager.get_job(job_id):
        raise HTTPException(status_code=404, detail="Job 不存在")
    return StreamingResponse(
        _job_sse_generator(job_id, after, request),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.post("/api/jobs/{job_id}/cancel")
async def cancel_job(job_id: str):
    _validate_artifact_id(job_id, "Job ID")
    try:
        job = _job_manager.cancel(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Job 不存在")
    return {"job": job}


@app.post("/api/cancel")
async def cancel():
    """兼容旧客户端：取消当前唯一活跃 Job。"""
    job = _job_manager.get_active_job()
    if not job:
        return {"status": "idle"}
    _job_manager.cancel(job["job_id"])
    return {"status": "cancelling", "job_id": job["job_id"]}


@app.get("/api/config")
async def get_config():
    """读取当前配置。"""
    config = _load_config()
    config_path = ROOT / "config" / "user_config.yaml"
    return {
        "config": config,
        "path": str(config_path),
    }


@app.put("/api/config")
async def put_config(request: Request):
    """更新配置并写入 YAML 文件。"""
    body = await request.json()

    # 读取现有配置
    current = _load_config()

    # 合并：只更新提供的部分
    def _deep_merge(base: dict, updates: dict) -> dict:
        result = dict(base)
        for key, value in updates.items():
            if key in result and isinstance(result[key], dict) and isinstance(value, dict):
                result[key] = _deep_merge(result[key], value)
            else:
                result[key] = value
        return result

    merged = _deep_merge(current, body)
    _save_config(merged)

    return {"status": "ok"}


# ── 会话持久化 API ────────────────────────────────────────────────────────────

_SESSIONS_DIR = ROOT / "data" / "sessions"


def _session_path(session_id: str) -> Path:
    return _SESSIONS_DIR / f"{session_id}.json"


def _load_all_sessions() -> list[dict]:
    """加载所有会话，按创建时间降序排列。"""
    if not _SESSIONS_DIR.exists():
        return []
    sessions = []
    for f in sorted(_SESSIONS_DIR.iterdir(), key=lambda p: p.stat().st_mtime, reverse=True):
        if f.suffix == ".json":
            try:
                with open(f, "r", encoding="utf-8") as fh:
                    sessions.append(json.load(fh))
            except (json.JSONDecodeError, OSError):
                continue
    return sessions


def _load_session(session_id: str) -> dict | None:
    path = _session_path(session_id)
    if not path.exists():
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        return None


def _save_session(session: dict) -> None:
    _SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
    path = _session_path(session["id"])
    tmp = path.with_suffix(".json.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(session, f, ensure_ascii=False, indent=2)
    tmp.replace(path)


def _delete_session_file(session_id: str) -> None:
    path = _session_path(session_id)
    if path.exists():
        path.unlink()


@app.get("/api/sessions")
async def list_sessions():
    """获取所有会话列表。"""
    sessions = _load_all_sessions()
    return {"sessions": sessions}


@app.post("/api/sessions")
async def create_session(request: Request):
    """创建新会话。"""
    body = await request.json()
    session = {
        "id": body.get("id", ""),
        "title": body.get("title", "新对话"),
        "createdAt": body.get("createdAt", 0),
        "messages": body.get("messages", []),
        "caseId": body.get("caseId", body.get("id", "")),
        "trialCounter": body.get("trialCounter", 0),
        "planId": body.get("planId", None),
        "status": body.get("status", "idle"),
        "activeJobId": body.get("activeJobId"),
        "activeMessageId": body.get("activeMessageId"),
        "lastEventId": body.get("lastEventId", 0),
    }
    _save_session(session)
    return {"status": "ok", "session": session}


@app.put("/api/sessions/{session_id}")
async def update_session(session_id: str, request: Request):
    """更新或创建会话（upsert）。"""
    existing = _load_session(session_id)
    body = await request.json()
    body["id"] = session_id

    if existing is None:
        # 不存在则创建
        session = {
            "id": session_id,
            "title": body.get("title", "新对话"),
            "createdAt": body.get("createdAt", 0),
            "messages": body.get("messages", []),
            "caseId": body.get("caseId", session_id),
            "trialCounter": body.get("trialCounter", 0),
            "planId": body.get("planId", None),
            "status": body.get("status", "idle"),
            "activeJobId": body.get("activeJobId"),
            "activeMessageId": body.get("activeMessageId"),
            "lastEventId": body.get("lastEventId", 0),
        }
    else:
        existing.update(body)
        if "messages" in body:
            existing["messages"] = body["messages"]
        session = existing

    _save_session(session)
    return {"status": "ok", "session": session}


@app.delete("/api/sessions/{session_id}")
async def delete_session(session_id: str):
    """删除会话。"""
    _delete_session_file(session_id)
    return {"status": "ok"}


# ── Trace / Evolution API ───────────────────────────────────────────────────


def _validate_artifact_id(value: str, label: str) -> str:
    import re
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", value or ""):
        raise HTTPException(status_code=400, detail=f"非法{label}")
    return value


@app.get("/api/traces")
async def list_traces(project_id: str = "", limit: int = 100):
    """列出结构化 Agent 运行轨迹。"""
    from agent.evolution.trace_store import TraceStore
    if project_id:
        _validate_artifact_id(project_id, "项目 ID")
    return {
        "traces": TraceStore().list_traces(project_id=project_id, limit=min(max(limit, 1), 500)),
    }


@app.get("/api/traces/{project_id}/{run_id}")
async def get_trace(project_id: str, run_id: str):
    """读取单次运行的完整 Trace。"""
    from agent.evolution.trace_store import TraceStore
    _validate_artifact_id(project_id, "项目 ID")
    _validate_artifact_id(run_id, "运行 ID")
    trace = TraceStore().get_trace(project_id, run_id)
    if trace is None:
        raise HTTPException(status_code=404, detail="Trace 不存在")
    return trace


@app.get("/api/evolution/candidates")
async def list_evolution_candidates(status: str = ""):
    from agent.evolution.skill_registry import SkillRegistry
    return {"candidates": SkillRegistry().list_candidates(status=status)}


@app.get("/api/evolution/skills")
async def list_evolution_skills():
    from agent.evolution.skill_registry import SkillRegistry
    return {"skills": SkillRegistry().list_skills()}


@app.post("/api/evolution/traces/{project_id}/{run_id}/distill")
async def distill_evolution_trace(project_id: str, run_id: str):
    """手动重跑某条 Trace 的候选经验提炼。"""
    from agent.evolution.distiller import ExperienceDistiller
    _validate_artifact_id(project_id, "项目 ID")
    _validate_artifact_id(run_id, "运行 ID")
    candidate = ExperienceDistiller().distill(project_id, run_id)
    if candidate is None:
        return {
            "status": "skipped",
            "reason": "Trace 不存在、未完成、质量门未通过或没有可提炼参数",
        }
    return {"status": "candidate", "candidate": candidate}


@app.post("/api/evolution/candidates/{candidate_id}/evaluate")
async def evaluate_evolution_candidate(candidate_id: str):
    from agent.evolution.controller import EvolutionController
    _validate_artifact_id(candidate_id, "候选 ID")
    try:
        report = EvolutionController().evaluate_candidate(candidate_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="候选不存在")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"status": "ok", "candidate_id": candidate_id, "report": report}


@app.post("/api/evolution/candidates/{candidate_id}/publish")
async def publish_evolution_candidate(candidate_id: str, request: Request):
    """发布通过评测的候选。要求显式 confirm=true，避免 Agent 自动发布。"""
    from agent.evolution.controller import EvolutionController
    _validate_artifact_id(candidate_id, "候选 ID")
    body = await request.json()
    if body.get("confirm") is not True:
        raise HTTPException(status_code=400, detail="发布需要 confirm=true")
    try:
        skill = EvolutionController().publish_candidate(candidate_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="候选不存在")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"status": "published", "skill": skill}


@app.post("/api/evolution/candidates/{candidate_id}/reject")
async def reject_evolution_candidate(candidate_id: str, request: Request):
    from agent.evolution.controller import EvolutionController
    _validate_artifact_id(candidate_id, "候选 ID")
    body = await request.json()
    reason = str(body.get("reason", "")).strip()
    if not reason:
        raise HTTPException(status_code=400, detail="拒绝原因不能为空")
    try:
        candidate = EvolutionController().reject_candidate(candidate_id, reason)
    except KeyError:
        raise HTTPException(status_code=404, detail="候选不存在")
    return {"status": "rejected", "candidate": candidate}


@app.post("/api/evolution/skills/{skill_id}/rollback")
async def rollback_evolution_skill(skill_id: str, request: Request):
    from agent.evolution.controller import EvolutionController
    _validate_artifact_id(skill_id, "Skill ID")
    body = await request.json()
    if body.get("confirm") is not True:
        raise HTTPException(status_code=400, detail="回滚需要 confirm=true")
    version = body.get("version")
    try:
        skill = EvolutionController().rollback_skill(
            skill_id,
            int(version) if version is not None else None,
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Skill 不存在")
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    return {"status": "rolled_back", "skill": skill}


# ── 静态文件服务（图片/绘图结果）────────────────────────────────────────────

MEDIA_DIR = ROOT / "data"
MEDIA_DIR.mkdir(parents=True, exist_ok=True)
app.mount("/api/media", StaticFiles(directory=str(MEDIA_DIR)), name="media")


# ── 文档 API ──────────────────────────────────────────────────────────────────

_DOCS_ROOT = ROOT / "docs"
_DOCS_ASSETS = _DOCS_ROOT / "assets"
_CATEGORY_LABELS = {"user": "使用指南", "dev": "开发文档"}

# 挂载文档静态资源（图片）
if _DOCS_ASSETS.exists():
    app.mount("/api/docs-assets", StaticFiles(directory=str(_DOCS_ASSETS)), name="docs_assets")


def _extract_title(path: Path) -> str:
    """从 markdown 文件提取第一个 # 标题。"""
    try:
        for line in path.read_text("utf-8").splitlines():
            line = line.strip()
            if line.startswith("# ") and not line.startswith("## "):
                return line[2:].strip()
    except OSError:
        pass
    return path.stem


@app.get("/api/docs")
async def list_docs():
    """返回文档目录列表。"""
    if not _DOCS_ROOT.exists():
        return {"categories": []}
    categories = []
    for cat_dir in sorted(_DOCS_ROOT.iterdir()):
        if cat_dir.is_dir() and cat_dir.name != "assets":
            files = []
            for f in sorted(cat_dir.glob("*.md")):
                files.append({
                    "id": f.stem,
                    "title": _extract_title(f),
                    "filename": f.name,
                })
            if files:
                categories.append({
                    "category": cat_dir.name,
                    "label": _CATEGORY_LABELS.get(cat_dir.name, cat_dir.name),
                    "files": files,
                })
    return {"categories": categories}


@app.get("/api/docs/{category}/{filename}")
async def get_doc(category: str, filename: str):
    """返回单个 markdown 文档的内容。"""
    # 防止路径穿越
    if ".." in category or ".." in filename or "/" in category or "/" in filename:
        raise HTTPException(status_code=400, detail="非法路径")
    path = _DOCS_ROOT / category / filename
    if not path.exists() or path.suffix != ".md":
        raise HTTPException(status_code=404, detail="文档不存在")
    content = path.read_text(encoding="utf-8")
    # 重写相对图片路径为后端地址
    content = content.replace("../assets/", "/api/docs-assets/")
    return {"content": content}


# ── 用户知识库 API ────────────────────────────────────────────────────────────

_log = logging.getLogger("server.knowledge")


@app.post("/api/knowledge/ingest")
async def ingest_knowledge(body: dict):
    """摄取知识（URL 或纯文本）。

    Request:
        {"source_type": "url"|"text", "source_value": "...",
         "title": "", "category": "", "tags": [], "preview": false}

    Response:
        {"status": "succeeded"|"preview"|"failed", "title": ..., ...}
    """
    try:
        source_type = body.get("source_type", "")
        source_value = body.get("source_value", "")
        if not source_type or not source_value:
            raise HTTPException(status_code=400, detail="source_type 和 source_value 必填")

        from app.knowledge_ingestion import ingest, IngestRequest

        req = IngestRequest(
            source_type=source_type,
            source_value=source_value,
            title=body.get("title", ""),
            category=body.get("category", ""),
            tags=body.get("tags"),
            author=body.get("author", "user"),
        )
        result = ingest(req, preview=body.get("preview", False))
        if result.status == "failed":
            return {"status": "failed", "error": result.error}
        return {
            "status": result.status,
            "title": result.title,
            "category": result.category,
            "tags": result.tags,
            "suggested_category": result.suggested_category,
            "suggested_tags": result.suggested_tags,
            "content": result.content,
            "store_result": result.store_result,
            "preview": result.preview,
        }
    except HTTPException:
        raise
    except Exception as e:
        _log.exception("知识摄取失败")
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/api/knowledge/upload")
async def upload_knowledge(
    file: UploadFile = File(...),
    title: str = Form(""),
    category: str = Form(""),
    tags: str = Form(""),
    author: str = Form("user"),
):
    """上传文件摄取知识（PDF, DOCX, PPTX, MD, TXT）。

    支持 multipart/form-data 上传，文件最大 50MB。
    """
    import shutil
    import tempfile

    MAX_SIZE = 50 * 1024 * 1024
    if file.size and file.size > MAX_SIZE:
        raise HTTPException(status_code=400, detail="文件超过大小限制 (50MB)")

    allowed = {".pdf", ".docx", ".pptx", ".md", ".txt", ".markdown", ".xlsx"}
    ext = Path(file.filename or "").suffix.lower()
    if ext not in allowed:
        raise HTTPException(
            status_code=400,
            detail=f"不支持的文件格式: {ext}，支持: {', '.join(allowed)}",
        )

    tmp_dir = Path(tempfile.mkdtemp(prefix="wpagent_upload_"))
    tmp_path = tmp_dir / f"upload{ext}"
    try:
        content = await file.read()
        tmp_path.write_bytes(content)

        from app.knowledge_ingestion import ingest, IngestRequest

        tag_list = [t.strip() for t in tags.split(",") if t.strip()] if tags else None
        req = IngestRequest(
            source_type="file",
            source_value=str(tmp_path),
            title=title,
            category=category,
            tags=tag_list,
            author=author,
        )
        result = ingest(req)
        if result.status == "failed":
            return {"status": "failed", "error": result.error}
        return {
            "status": result.status,
            "title": result.title,
            "category": result.category,
            "tags": result.tags,
            "store_result": result.store_result,
        }
    except HTTPException:
        raise
    except Exception as e:
        _log.exception("文件上传摄取失败")
        raise HTTPException(status_code=500, detail=str(e))
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


@app.get("/api/knowledge/user")
async def list_user_knowledge(category: str = ""):
    """列出用户导入的知识。"""
    from app.knowledge_ingestion.storage import list_user_knowledge as _list
    items = _list(category=category)
    return {"total": len(items), "items": items}


@app.delete("/api/knowledge/user/{filename:path}")
async def delete_user_knowledge(filename: str):
    """删除用户导入的知识文件。"""
    from app.knowledge_ingestion.storage import delete_user_knowledge as _delete
    result = _delete(filename)
    if result["status"] == "failed":
        raise HTTPException(status_code=404, detail=result["error"])
    return result


# ── 独立启动 ─────────────────────────────────────────────────────────────────


def start(port: int = 8000, host: str = "127.0.0.1"):
    """启动 FastAPI 服务器。"""
    # 先加载配置、初始化日志输出，再初始化 agent
    config = _load_config()
    log_dir = str(ROOT / config.get("local", {}).get("log_dir", "data/logs"))

    from agent.output import init_output, info
    init_output(log_dir)

    _init_agent()

    info(f"WPAgent 服务器启动于 http://{host}:{port}")
    info(f"API 文档: http://{host}:{port}/docs")

    uvicorn.run(app, host=host, port=port, log_level="warning")


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="WPAgent FastAPI 服务器")
    parser.add_argument("--port", type=int, default=8000, help="监听端口")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="监听地址")
    args = parser.parse_args()
    start(args.port, args.host)
