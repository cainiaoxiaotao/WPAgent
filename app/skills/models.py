"""Skill 文档加载模型。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class SkillDocument:
    """已加载的 Skill 文档。"""

    name: str
    path: str
    content: str
    kind: str = "top_level"
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_prompt_block(self) -> str:
        """转为可注入 system context 的文本块。"""
        return (
            f"## Skill: {self.name}\n"
            f"kind: {self.kind}\n"
            f"path: {self.path}\n\n"
            f"{self.content.strip()}\n"
        )


@dataclass
class SkillLoadBundle:
    """一次 Router 输出对应的 Skill 加载结果。"""

    top_level_skills: list[SkillDocument] = field(default_factory=list)
    backend_skills_by_parent: dict[str, list[SkillDocument]] = field(default_factory=dict)

    def all_documents(self, include_backend: bool = False) -> list[SkillDocument]:
        """返回已加载文档列表。默认只返回顶层 Skill。"""
        docs = list(self.top_level_skills)
        if include_backend:
            for backend_docs in self.backend_skills_by_parent.values():
                docs.extend(backend_docs)
        return docs
