"""Versioned candidate and published skill registry."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from agent.evolution.utils import atomic_write_json, read_json, utc_now

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_KNOWLEDGE_ROOT = ROOT / "knowledge"


def _matches(conditions: dict, context: dict) -> tuple[bool, float]:
    if not conditions:
        return True, 0.1
    matched = 0
    considered = 0
    for key, expected in conditions.items():
        if expected in (None, "", [], {}):
            continue
        considered += 1
        actual = context.get(key)
        if isinstance(expected, list):
            if actual in expected or (
                isinstance(actual, list) and any(item in expected for item in actual)
            ):
                matched += 1
        elif actual == expected:
            matched += 1
        elif isinstance(expected, str) and isinstance(actual, str):
            if expected.lower() in actual.lower():
                matched += 1
    if considered == 0:
        return True, 0.1
    score = matched / considered
    return score >= 0.6, score


class SkillRegistry:
    def __init__(self, knowledge_root: Path | None = None):
        self.root = knowledge_root or DEFAULT_KNOWLEDGE_ROOT
        self.candidates_dir = self.root / "candidates"
        self.skills_dir = self.root / "skills"
        self.archive_dir = self.root / "skill_archive"

    def create_candidate(
        self,
        title: str,
        summary: str,
        conditions: dict | None = None,
        recommended_params: dict | None = None,
        procedure: list[dict] | None = None,
        evidence: list[str] | None = None,
        tags: list[str] | None = None,
        created_by: str = "agent",
    ) -> dict:
        candidate_id = f"candidate_{uuid.uuid4().hex[:12]}"
        data = {
            "schema_version": 1,
            "id": candidate_id,
            "title": title,
            "summary": summary,
            "status": "candidate",
            "version": 1,
            "conditions": conditions or {},
            "recommended_params": recommended_params or {},
            "procedure": procedure or [],
            "evidence": evidence or [],
            "tags": tags or [],
            "created_by": created_by,
            "created_at": utc_now(),
            "updated_at": utc_now(),
            "evaluation": None,
        }
        atomic_write_json(self.candidates_dir / f"{candidate_id}.json", data)
        return data

    def list_candidates(self, status: str = "") -> list[dict]:
        return self._list_dir(self.candidates_dir, status)

    def get_candidate(self, candidate_id: str) -> dict | None:
        return read_json(self.candidates_dir / f"{candidate_id}.json", None)

    def save_candidate(self, candidate: dict) -> None:
        candidate["updated_at"] = utc_now()
        atomic_write_json(self.candidates_dir / f"{candidate['id']}.json", candidate)

    def reject_candidate(self, candidate_id: str, reason: str) -> dict:
        candidate = self.get_candidate(candidate_id)
        if not candidate:
            raise KeyError(candidate_id)
        candidate["status"] = "rejected"
        candidate["rejection_reason"] = reason
        self.save_candidate(candidate)
        return candidate

    def publish_candidate(self, candidate_id: str, evaluation: dict) -> dict:
        candidate = self.get_candidate(candidate_id)
        if not candidate:
            raise KeyError(candidate_id)
        if not evaluation.get("passed"):
            raise ValueError("candidate evaluation did not pass")
        if candidate.get("status") != "approved":
            raise ValueError("candidate must be approved before publishing")

        skill_id = candidate.get("skill_id") or candidate["id"].replace("candidate_", "skill_")
        existing = self.get_skill(skill_id)
        version = int(existing.get("version", 0)) + 1 if existing else 1
        if existing:
            archive = self.archive_dir / skill_id / f"v{existing['version']}.json"
            atomic_write_json(archive, existing)

        skill = {
            **candidate,
            "id": skill_id,
            "candidate_id": candidate_id,
            "status": "published",
            "version": version,
            "published_at": utc_now(),
            "evaluation": evaluation,
        }
        atomic_write_json(self.skills_dir / f"{skill_id}.json", skill)
        candidate["status"] = "published"
        candidate["skill_id"] = skill_id
        candidate["evaluation"] = evaluation
        self.save_candidate(candidate)
        return skill

    def rollback(self, skill_id: str, version: int | None = None) -> dict:
        current = self.get_skill(skill_id)
        if not current:
            raise KeyError(skill_id)
        archive_dir = self.archive_dir / skill_id
        versions = sorted(
            archive_dir.glob("v*.json"),
            key=lambda path: int(path.stem.removeprefix("v")),
        )
        if version is not None:
            target_path = archive_dir / f"v{version}.json"
        elif versions:
            target_path = versions[-1]
        else:
            raise ValueError("no archived version available")
        target = read_json(target_path, None)
        if not target:
            raise ValueError("archived version is unreadable")
        atomic_write_json(archive_dir / f"v{current['version']}.json", current)
        target["status"] = "published"
        target["rolled_back_at"] = utc_now()
        atomic_write_json(self.skills_dir / f"{skill_id}.json", target)
        return target

    def list_skills(self) -> list[dict]:
        return self._list_dir(self.skills_dir, "published")

    def get_skill(self, skill_id: str) -> dict | None:
        return read_json(self.skills_dir / f"{skill_id}.json", None)

    def match(self, context: dict, limit: int = 5) -> list[dict]:
        matches = []
        for skill in self.list_skills():
            ok, score = _matches(skill.get("conditions", {}), context)
            if ok:
                matches.append({**skill, "match_score": round(score, 4)})
        matches.sort(
            key=lambda item: (
                item.get("match_score", 0),
                item.get("evaluation", {}).get("score", 0),
            ),
            reverse=True,
        )
        return matches[:limit]

    @staticmethod
    def _list_dir(path: Path, status: str = "") -> list[dict]:
        if not path.exists():
            return []
        items = []
        for file in path.glob("*.json"):
            data = read_json(file, None)
            if data and (not status or data.get("status") == status):
                items.append(data)
        items.sort(key=lambda item: item.get("updated_at", item.get("created_at", "")), reverse=True)
        return items
