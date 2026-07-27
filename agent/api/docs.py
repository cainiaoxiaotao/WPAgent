"""Documentation API routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, HTTPException

from agent.api.dependencies import ROOT
from agent.api.utils import extract_markdown_title


router = APIRouter(prefix="/api/docs", tags=["docs"])

DOCS_ROOT = ROOT / "docs"
CATEGORY_LABELS = {
    "user": "使用指南",
    "dev": "开发文档",
    "design": "设计文档",
    "runbooks": "运行手册",
}
PUBLIC_CATEGORIES = {"user", "dev", "design", "runbooks"}
CATEGORY_ORDER = {
    "user": 10,
    "design": 20,
    "runbooks": 30,
    "dev": 40,
}
DOC_ORDER = {
    "user": {
        "README.md": 10,
        "quickstart.md": 20,
        "configuration.md": 30,
        "cli-usage.md": 40,
        "frontend-usage.md": 50,
        "wrf-workflow.md": 60,
        "palm-workflow.md": 70,
        "wrf-to-palm-workflow.md": 80,
        "optimization-workflow.md": 90,
        "experience-and-knowledge.md": 100,
        "data-and-artifacts.md": 110,
        "logs-and-troubleshooting.md": 120,
    },
    "design": {
        "README.md": 10,
        "lifecycle.md": 20,
        "identity-model.md": 30,
        "skill-loading.md": 40,
        "tool-loading.md": 50,
        "artifact-management.md": 60,
        "recovery-routing.md": 70,
        "optimization-loop.md": 80,
        "experience-evolution.md": 90,
    },
    "runbooks": {
        "README.md": 10,
        "wrf-standard-run.md": 20,
        "wrf-fdda-run.md": 30,
        "era5-and-data-reuse.md": 40,
        "wrf-failure-diagnosis.md": 50,
        "wrf-to-palm-run.md": 60,
        "palm-driver-generation.md": 70,
        "palm-smoke-test.md": 80,
        "optimization-closure.md": 90,
        "failure-recovery.md": 100,
    },
    "dev": {
        "README.md": 10,
        "architecture.md": 20,
        "entrypoints-and-api.md": 30,
        "runtime-mainline.md": 40,
        "skill-and-tool-development.md": 50,
        "lifecycle-development.md": 60,
        "logging-and-debugging.md": 70,
        "configuration-development.md": 80,
        "testing.md": 90,
        "release-process.md": 100,
        "commit-boundaries.md": 110,
    },
}
HIDDEN_DOCS = {
    "user": {
        "08-runtime-pseudocode.md",
        "lifecycle.md",
    },
}


# 判断某个文档分类是否应该在前端显示。
def _is_public_category(category: str) -> bool:
    return category in PUBLIC_CATEGORIES


# 判断某个 Markdown 文件是否应该在前端显示。
def _is_public_doc(category: str, filename: str) -> bool:
    return filename not in HIDDEN_DOCS.get(category, set())


# 返回文档分类在前端列表中的排序键。
def _category_sort_key(path: Path) -> tuple[int, str]:
    return (CATEGORY_ORDER.get(path.name, 999), path.name)


# 返回同一分类下单个文档的排序键。
def _doc_sort_key(category: str, path: Path) -> tuple[int, str]:
    return (DOC_ORDER.get(category, {}).get(path.name, 999), path.name)


# 列出文档目录。
@router.get("")
async def list_docs():
    if not DOCS_ROOT.exists():
        return {"categories": []}
    categories = []
    for category_dir in sorted(DOCS_ROOT.iterdir(), key=_category_sort_key):
        if category_dir.is_dir() and _is_public_category(category_dir.name):
            files = []
            for path in sorted(
                category_dir.glob("*.md"),
                key=lambda item: _doc_sort_key(category_dir.name, item),
            ):
                if not _is_public_doc(category_dir.name, path.name):
                    continue
                files.append({
                    "id": path.stem,
                    "title": extract_markdown_title(path),
                    "filename": path.name,
                })
            if files:
                categories.append({
                    "category": category_dir.name,
                    "label": CATEGORY_LABELS.get(category_dir.name, category_dir.name),
                    "files": files,
                })
    return {"categories": categories}


# 读取单个 Markdown 文档。
@router.get("/{category}/{filename}")
async def get_doc(category: str, filename: str):
    if ".." in category or ".." in filename or "/" in category or "/" in filename:
        raise HTTPException(status_code=400, detail="非法路径")
    if not _is_public_category(category) or not _is_public_doc(category, filename):
        raise HTTPException(status_code=404, detail="文档不存在")
    path = Path(DOCS_ROOT / category / filename)
    if not path.exists() or path.suffix != ".md":
        raise HTTPException(status_code=404, detail="文档不存在")
    content = path.read_text(encoding="utf-8")
    content = content.replace("../assets/", "/api/docs-assets/")
    return {"content": content}
