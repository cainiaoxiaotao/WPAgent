"""SkillLoader — 按需加载 skills/{name}/SKILL.md 下的 Skill 文档。

本模块只负责读取和校验 Skill 文档，不执行 tool，不调用 LLM。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import yaml

from app.skills.models import SkillDocument, SkillLoadBundle


class SkillLoadError(ValueError):
    """Skill 加载失败。"""


class InvalidSkillNameError(SkillLoadError):
    """Skill 名称非法。"""


class SkillNotFoundError(SkillLoadError):
    """Skill 文档不存在。"""


_SKILL_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")

_DEFAULT_BACKEND_SKILLS_BY_PARENT = {
    "palm-driver-generation": ["palmpy-workflow", "wrf4palm-workflow"],
}


class SkillLoader:
    """从 refactor/skills 目录按需加载 Skill 文档。"""

    def __init__(
        self,
        skills_root: str | Path | None = None,
        backend_skills_by_parent: dict[str, list[str]] | None = None,
    ) -> None:
        if skills_root is None:
            v4_root = Path(__file__).resolve().parents[2]
            skills_root = v4_root / "skills"
        self.skills_root = Path(skills_root).resolve()
        self.backend_skills_by_parent = (
            backend_skills_by_parent or _DEFAULT_BACKEND_SKILLS_BY_PARENT
        )

    def validate_skill_name(self, skill_name: str) -> None:
        """校验 Skill 名称，禁止路径逃逸和任意文件读取。"""
        if not _SKILL_NAME_RE.match(skill_name):
            raise InvalidSkillNameError(f"非法 Skill 名称: {skill_name}")

    def _resolve_skill_path(self, skill_name: str) -> Path:
        self.validate_skill_name(skill_name)
        path = (self.skills_root / skill_name / "SKILL.md").resolve()
        try:
            path.relative_to(self.skills_root)
        except ValueError:
            raise SkillNotFoundError(f"Skill 路径逃逸: {skill_name}")
        if path.exists() and path.is_file():
            return path
        raise SkillNotFoundError(f"Skill 文档不存在: {skill_name}")

    def is_backend_skill(self, skill_name: str) -> bool:
        """判断某 Skill 是否为 backend 子类。"""
        return any(
            skill_name in backend_names
            for backend_names in self.backend_skills_by_parent.values()
        )

    def _discover_skill_names(self) -> list[str]:
        """发现可用 Skill 名称（子目录中的 SKILL.md）。"""
        if not self.skills_root.exists():
            return []
        return sorted(
            d.name for d in self.skills_root.iterdir()
            if d.is_dir() and (d / "SKILL.md").exists()
        )

    def list_skill_names(self, include_backend: bool = True) -> list[str]:
        """列出可用 Skill 名称。"""
        names = self._discover_skill_names()
        if include_backend:
            return names
        return [name for name in names if not self.is_backend_skill(name)]

    def list_top_level_skill_names(self) -> list[str]:
        """列出顶层 Skill 名称。"""
        return self.list_skill_names(include_backend=False)

    @staticmethod
    def _parse_frontmatter(content: str) -> tuple[dict, str]:
        """解析 YAML frontmatter，返回 (metadata, body)。"""
        if not content.startswith("---"):
            return {}, content
        parts = content.split("---", 2)
        if len(parts) < 3:
            return {}, content
        try:
            metadata = yaml.safe_load(parts[1]) or {}
        except Exception:
            metadata = {}
        return metadata, parts[2].strip()

    def load_skill(self, skill_name: str, kind: str | None = None) -> SkillDocument:
        """加载单个 Skill 文档。"""
        path = self._resolve_skill_path(skill_name)
        resolved_kind = kind or ("backend" if self.is_backend_skill(skill_name) else "top_level")
        raw = path.read_text(encoding="utf-8")
        metadata, body = self._parse_frontmatter(raw)
        return SkillDocument(
            name=skill_name,
            path=str(path),
            content=body,
            kind=resolved_kind,
            metadata=metadata,
        )

    def load_many(self, skill_names: list[str], kind: str | None = None) -> list[SkillDocument]:
        """按顺序加载多个 Skill 文档。"""
        return [self.load_skill(name, kind=kind) for name in skill_names]

    def resolve_required_skill_names(self, skill_names: list[str]) -> list[str]:
        """递归展开 requires_skills，并让依赖始终排在目标 Skill 前面。"""
        resolved_names: list[str] = []
        resolved_set: set[str] = set()
        visiting_names: list[str] = []

        def visit(skill_name: str) -> None:
            if skill_name in resolved_set:
                return
            if skill_name in visiting_names:
                cycle = " → ".join([*visiting_names, skill_name])
                raise SkillLoadError(f"Skill 依赖出现循环: {cycle}")

            document = self.load_skill(skill_name)
            required_names = document.metadata.get("requires_skills", [])
            if not isinstance(required_names, list) or not all(
                isinstance(name, str) and name for name in required_names
            ):
                raise SkillLoadError(
                    f"Skill {skill_name} 的 requires_skills 必须是字符串列表"
                )

            visiting_names.append(skill_name)
            for required_name in required_names:
                visit(required_name)
            visiting_names.pop()
            resolved_set.add(skill_name)
            resolved_names.append(skill_name)

        for skill_name in skill_names:
            visit(skill_name)
        return resolved_names

    def load_many_with_dependencies(
        self,
        skill_names: list[str],
        kind: str | None = None,
    ) -> list[SkillDocument]:
        """加载请求 Skill 及其递归依赖，保持依赖优先且无重复。"""
        resolved_names = self.resolve_required_skill_names(skill_names)
        return self.load_many(resolved_names, kind=kind)

    def load_backend_skills_by_parent(
        self,
        backend_skills_by_parent: dict[str, list[str]],
    ) -> dict[str, list[SkillDocument]]:
        """按父级 Skill 加载 backend 子类文档。"""
        loaded: dict[str, list[SkillDocument]] = {}
        for parent, backend_names in backend_skills_by_parent.items():
            loaded[parent] = [
                self.load_skill(backend_name, kind="backend")
                for backend_name in backend_names
            ]
        return loaded

    def load_for_intent_result(self, intent_result: Any) -> SkillLoadBundle:
        """根据 Router 的 IntentResult 加载顶层和 backend Skill 文档。"""
        skills_to_load = list(getattr(intent_result, "skills_to_load", []) or [])
        backend_mapping = dict(
            getattr(intent_result, "backend_skills_to_load_by_parent", {}) or {}
        )
        return SkillLoadBundle(
            top_level_skills=self.load_many(skills_to_load, kind="top_level"),
            backend_skills_by_parent=self.load_backend_skills_by_parent(backend_mapping),
        )

    @staticmethod
    def build_prompt_context(
        documents: list[SkillDocument],
        title: str = "Loaded Skills",
    ) -> str:
        """把多个 SkillDocument 拼成一段可注入的上下文。"""
        blocks = [f"# {title}"]
        blocks.extend(doc.to_prompt_block() for doc in documents)
        return "\n\n---\n\n".join(blocks)
