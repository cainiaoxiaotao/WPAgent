"""FastAPI application factory."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from agent.api import artifacts, agent_runs, config, conversations, docs, health, knowledge, traces
from agent.api.dependencies import ROOT
from app.version import __version__


# 创建 FastAPI app，并集中挂载所有 router 和静态资源。
def create_app() -> FastAPI:
    app = FastAPI(title="WPAgent API", version=__version__)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health.router)
    app.include_router(artifacts.router)
    app.include_router(agent_runs.router)
    app.include_router(config.router)
    app.include_router(conversations.router)
    app.include_router(traces.router)
    app.include_router(docs.router)
    app.include_router(knowledge.router)

    docs_assets = ROOT / "docs" / "assets"
    if docs_assets.exists():
        app.mount(
            "/api/docs-assets",
            StaticFiles(directory=str(docs_assets)),
            name="docs_assets",
        )

    return app
