"""ArtifactManager — SimulationCase 产物登记管理。"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import re
import shutil
from typing import Any
import zipfile

from app.common.conversation import ConversationManager
from app.common.log_events import log_artifact_event
from app.common.models import Artifact
from app.common.project import ProjectManager
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager


_ARTIFACT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
_ARTIFACT_CATEGORY_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_FULL_HASH_LIMIT_BYTES = 64 * 1024 * 1024
ARTIFACT_LOCATION_KINDS = frozenset({
    "local_file",
    "local_directory",
    "remote_file",
    "remote_directory",
    "url",
})
ARTIFACT_LIFECYCLE_STATUSES = frozenset({
    "registered",
    "available",
    "verified",
    "missing",
    "archived",
})
ARTIFACT_ALLOWED_TRANSITIONS = {
    "registered": frozenset({"available", "verified", "missing", "archived"}),
    "available": frozenset({"verified", "missing", "archived"}),
    "verified": frozenset({"missing", "archived"}),
    "missing": frozenset({"available", "verified", "archived"}),
    "archived": frozenset(),
}


def _filesystem_path(path: str | Path) -> Path:
    """Return a Windows long-path-safe Path for filesystem operations."""
    value = Path(path)
    if os.name != "nt":
        return value
    text = str(value.absolute())
    if text.startswith("\\\\?\\"):
        return Path(text)
    if text.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + text[2:])
    return Path("\\\\?\\" + text)


# 校验 Artifact 是否允许从当前状态切换到目标状态。
def validate_artifact_transition(previous_status: str, target_status: str) -> None:
    """允许文件重新出现，但拒绝归档产物被静默恢复。"""
    if previous_status == target_status:
        return
    allowed_targets = ARTIFACT_ALLOWED_TRANSITIONS.get(previous_status)
    if allowed_targets is None or target_status not in allowed_targets:
        raise ValueError(
            f"不允许的 Artifact 状态转换: {previous_status} -> {target_status}"
        )


def _primary_location(artifact: Artifact) -> str:
    """Return the first human-readable location recorded for an Artifact."""
    for location in artifact.locations:
        for field_name in ("path", "url", "uri"):
            value = location.get(field_name)
            if value:
                return str(value)
    return ""


# 计算小型文件的完整哈希；大型数值模拟文件使用大小和修改时间构成内容指纹。
def _file_sha256(path: Path) -> str | None:
    if path.stat().st_size > _FULL_HASH_LIMIT_BYTES:
        return None
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _full_file_sha256(path: Path) -> str:
    """Return a complete SHA-256 hash for one archived source file."""
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _publish_optimization_archive(
    source_paths: list[Path],
    artifact_dir: Path,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Publish an optimization directory as one ZIP plus a content manifest."""
    archive_path = artifact_dir / "optimization_bundle.zip"
    manifest_path = artifact_dir / "optimization_bundle.manifest.json"
    filesystem_archive = _filesystem_path(archive_path)
    filesystem_manifest = _filesystem_path(manifest_path)
    manifest_files: list[dict[str, Any]] = []
    archive_names: set[str] = set()
    single_directory = len(source_paths) == 1 and _filesystem_path(
        source_paths[0]
    ).is_dir()

    with filesystem_archive.open("w+b") as archive_file:
        with zipfile.ZipFile(
            archive_file,
            mode="w",
            compression=zipfile.ZIP_DEFLATED,
            allowZip64=True,
        ) as archive:
            for source in source_paths:
                filesystem_source = _filesystem_path(source)
                if filesystem_source.is_file():
                    entries = [(filesystem_source, Path(source.name))]
                else:
                    prefix = Path() if single_directory else Path(source.name)
                    entries = [
                        (
                            child,
                            prefix / child.relative_to(filesystem_source),
                        )
                        for child in filesystem_source.rglob("*")
                        if child.is_file()
                    ]

                for child, relative_path in entries:
                    archive_name = relative_path.as_posix()
                    if archive_name == "_wpagent_manifest.json":
                        raise ValueError(
                            "优化包源目录包含保留文件名: _wpagent_manifest.json"
                        )
                    if archive_name in archive_names:
                        raise ValueError(
                            f"优化包内存在重复路径: {archive_name}"
                        )
                    archive_names.add(archive_name)
                    stat = child.stat()
                    manifest_files.append({
                        "path": archive_name,
                        "size_bytes": stat.st_size,
                        "sha256": _full_file_sha256(child),
                    })
                    with child.open("rb") as source_file:
                        with archive.open(archive_name, "w") as target_file:
                            shutil.copyfileobj(
                                source_file,
                                target_file,
                                length=1024 * 1024,
                            )

            canonical_files = json.dumps(
                manifest_files,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode("utf-8")
            archive_manifest = {
                "schema_version": "1.0",
                "artifact_type": "optimization_bundle",
                "file_count": len(manifest_files),
                "size_bytes": sum(
                    item["size_bytes"] for item in manifest_files
                ),
                "content_fingerprint": hashlib.sha256(
                    canonical_files
                ).hexdigest(),
                "files": manifest_files,
            }
            manifest_text = json.dumps(
                archive_manifest,
                ensure_ascii=False,
                indent=2,
            )
            archive.writestr(
                "_wpagent_manifest.json",
                manifest_text.encode("utf-8"),
            )

    filesystem_manifest.write_text(manifest_text, encoding="utf-8")
    return (
        [
            {"kind": "local_file", "path": str(archive_path)},
            {"kind": "local_file", "path": str(manifest_path)},
        ],
        archive_manifest,
    )


# 收集 Artifact 本地位置的不可变内容摘要，供发布、展示和后续校验共同使用。
def build_local_content_metadata(
    locations: list[dict[str, Any]],
) -> dict[str, Any]:
    manifest: list[dict[str, Any]] = []
    missing_paths: list[str] = []
    local_location_count = 0
    resolved_files: list[Path] = []

    for location_index, location in enumerate(locations):
        kind = location.get("kind")
        if kind not in {"local_file", "local_directory"}:
            continue
        local_location_count += 1
        raw_path = str(location.get("path") or "")
        display_path = Path(raw_path)
        path = _filesystem_path(display_path)
        if kind == "local_file":
            if not path.is_file():
                missing_paths.append(raw_path)
                continue
            stat = path.stat()
            manifest.append({
                "location_index": location_index,
                "relative_path": display_path.name,
                "size_bytes": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
                "sha256": _file_sha256(path),
            })
            resolved_files.append(path)
            continue

        if not path.is_dir():
            missing_paths.append(raw_path)
            continue
        for child in sorted(item for item in path.rglob("*") if item.is_file()):
            stat = child.stat()
            manifest.append({
                "location_index": location_index,
                "relative_path": child.relative_to(path).as_posix(),
                "size_bytes": stat.st_size,
                "mtime_ns": stat.st_mtime_ns,
                "sha256": _file_sha256(child),
            })
            resolved_files.append(child)

    canonical_manifest = json.dumps(
        manifest,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    metadata: dict[str, Any] = {
        "manifest": manifest,
        "manifest_file_count": len(manifest),
        "manifest_size_bytes": sum(item["size_bytes"] for item in manifest),
        "content_fingerprint": hashlib.sha256(canonical_manifest).hexdigest(),
        "local_location_count": local_location_count,
    }
    if missing_paths:
        metadata["missing_local_paths"] = missing_paths
    if len(manifest) == 1:
        metadata["sha256"] = manifest[0].get("sha256")
        metadata["size_bytes"] = manifest[0]["size_bytes"]
        metadata["mime_type"] = (
            mimetypes.guess_type(manifest[0]["relative_path"])[0]
            or "application/octet-stream"
        )
    image_checks: list[dict[str, Any]] = []
    for path in resolved_files:
        if mimetypes.guess_type(path.name)[0] not in {
            "image/png",
            "image/jpeg",
            "image/gif",
            "image/webp",
            "image/tiff",
        }:
            continue
        check: dict[str, Any] = {"file": path.name, "readable": False}
        try:
            from PIL import Image, ImageStat

            with Image.open(path) as image:
                image.load()
                variance = ImageStat.Stat(image.convert("RGB")).var
                check.update({
                    "readable": True,
                    "format": image.format,
                    "mode": image.mode,
                    "width": image.width,
                    "height": image.height,
                    "nonblank": any(value > 0 for value in variance),
                })
        except Exception as exc:
            check["error"] = str(exc)
        image_checks.append(check)
    if image_checks:
        metadata["image_checks"] = image_checks
    return metadata


class ArtifactManager:
    """SimulationCase 下的 Artifact 注册、查询和验证。"""

    @staticmethod
    def _validate_artifact_id(artifact_id: str) -> None:
        if not _ARTIFACT_ID_PATTERN.fullmatch(artifact_id):
            raise ValueError(
                "artifact_id 必须以字母或数字开头，只能包含字母、数字、"
                "下划线、短横线和点，长度不超过 128 个字符。"
            )

    @staticmethod
    def _validate_lifecycle_status(lifecycle_status: str) -> None:
        """校验 Artifact 生命周期状态。"""
        if lifecycle_status not in ARTIFACT_LIFECYCLE_STATUSES:
            raise ValueError(f"不支持的 Artifact 状态: {lifecycle_status}")

    @staticmethod
    def _validate_locations(locations: list[dict[str, Any]]) -> None:
        """校验 Artifact 位置描述，保证登记与验证使用同一套结构。"""
        if not isinstance(locations, list):
            raise ValueError("Artifact locations 必须是数组。")
        for index, location in enumerate(locations, start=1):
            if not isinstance(location, dict):
                raise ValueError(f"第 {index} 个 Artifact location 必须是对象。")
            kind = location.get("kind")
            if kind not in ARTIFACT_LOCATION_KINDS:
                supported = "、".join(sorted(ARTIFACT_LOCATION_KINDS))
                raise ValueError(
                    f"第 {index} 个 Artifact location kind 不受支持: {kind}；"
                    f"可选值: {supported}"
                )
            value_field = "url" if kind == "url" else "path"
            value = location.get(value_field)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"第 {index} 个 Artifact location 缺少非空 {value_field}。"
                )

    @classmethod
    def ensure_storage_dir(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        *parts: str,
    ) -> Path:
        """在当前 SimulationCase 的 artifacts 下创建并返回受控存储目录。"""
        cls._ensure_parent_exists(project_id, conversation_id, simulation_case_id)
        directory = StateManager._resolve(
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
            "artifacts",
            *parts,
        )
        _filesystem_path(directory).mkdir(parents=True, exist_ok=True)
        return directory

    @staticmethod
    def _registry_path(
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> tuple[str, ...]:
        return (
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
            "artifacts",
            "registry.json",
        )

    @classmethod
    def _ensure_parent_exists(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        workflow_step_id: str | None = None,
    ) -> None:
        ProjectManager._validate_project_id(project_id)
        ConversationManager._validate_conversation_id(conversation_id)
        SimulationCaseManager._validate_simulation_case_id(simulation_case_id)
        if ProjectManager.get_project(project_id) is None:
            raise ValueError(f"project_id 不存在: {project_id}")
        if ConversationManager.get_conversation(project_id, conversation_id) is None:
            raise ValueError(f"conversation_id 不存在: {conversation_id}")
        if (
            SimulationCaseManager.get_simulation_case(
                project_id,
                conversation_id,
                simulation_case_id,
            )
            is None
        ):
            raise ValueError(f"simulation_case_id 不存在: {simulation_case_id}")
        if workflow_step_id is not None:
            WorkflowStepManager._validate_workflow_step_id(workflow_step_id)
            if (
                WorkflowStepManager.get_workflow_step(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    workflow_step_id,
                )
                is None
            ):
                raise ValueError(f"workflow_step_id 不存在: {workflow_step_id}")

    @classmethod
    def _load_registry(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
    ) -> dict[str, dict[str, Any]]:
        data = StateManager.load_json(
            *cls._registry_path(project_id, conversation_id, simulation_case_id)
        )
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise ValueError("artifact registry 必须是对象。")
        return data

    @classmethod
    def _save_registry(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        registry: dict[str, dict[str, Any]],
    ) -> None:
        StateManager.save_json(
            dict(sorted(registry.items())),
            *cls._registry_path(project_id, conversation_id, simulation_case_id),
        )

    @classmethod
    def create_artifact(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        artifact_id: str,
        metadata: dict[str, Any] | None = None,
        *,
        name: str | None = None,
        description: str = "",
        artifact_type: str = "",
        workflow_step_id: str | None = None,
        locations: list[dict[str, Any]] | None = None,
        lifecycle_status: str = "registered",
        source: dict[str, Any] | None = None,
    ) -> Artifact:
        """创建并注册新的 Artifact，拒绝重复 ID 覆盖已有产物。"""
        cls._validate_artifact_id(artifact_id)
        cls._ensure_parent_exists(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
        existing = cls.get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if existing:
            raise ValueError(f"artifact_id 已存在: {artifact_id}")

        resolved_locations = locations or []
        cls._validate_locations(resolved_locations)
        cls._validate_lifecycle_status(lifecycle_status)
        content_metadata = build_local_content_metadata(resolved_locations)
        artifact = Artifact(
            artifact_id=artifact_id,
            project_id=project_id,
            conversation_id=conversation_id,
            simulation_case_id=simulation_case_id,
            workflow_step_id=workflow_step_id,
            name=name or artifact_id,
            description=description,
            artifact_type=artifact_type,
            locations=resolved_locations,
            lifecycle_status=lifecycle_status,
            source=source or {},
            metadata={**(metadata or {}), **content_metadata},
        )
        return cls.register_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact,
        )

    @classmethod
    def register_artifact(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        artifact: Artifact,
    ) -> Artifact:
        """注册或覆盖一个 Artifact。"""
        cls._validate_artifact_id(artifact.artifact_id)
        if artifact.project_id != project_id:
            raise ValueError("artifact.project_id 与传入 project_id 不一致。")
        if artifact.conversation_id != conversation_id:
            raise ValueError(
                "artifact.conversation_id 与传入 conversation_id 不一致。"
            )
        if artifact.simulation_case_id != simulation_case_id:
            raise ValueError(
                "artifact.simulation_case_id 与传入 simulation_case_id 不一致。"
            )
        cls._ensure_parent_exists(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact.workflow_step_id,
        )
        cls._validate_locations(artifact.locations)
        cls._validate_lifecycle_status(artifact.lifecycle_status)
        artifact.updated_at = datetime.now().isoformat()
        registry = cls._load_registry(project_id, conversation_id, simulation_case_id)
        previous = registry.get(artifact.artifact_id)
        registry[artifact.artifact_id] = artifact.to_dict()
        cls._save_registry(project_id, conversation_id, simulation_case_id, registry)
        if artifact.workflow_step_id:
            step = WorkflowStepManager.get_workflow_step(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact.workflow_step_id,
            )
            if step is not None and artifact.artifact_id not in step.output_artifact_ids:
                WorkflowStepManager.update_workflow_step(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    artifact.workflow_step_id,
                    {
                        "output_artifact_ids": [
                            *step.output_artifact_ids,
                            artifact.artifact_id,
                        ]
                    },
                )
        log_artifact_event(
            "registered" if previous is None else "updated",
            artifact.artifact_id,
            artifact.artifact_type,
            artifact.lifecycle_status,
            location=_primary_location(artifact),
            previous_status=str((previous or {}).get("lifecycle_status", "")),
        )
        return artifact

    @classmethod
    def get_artifact(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        artifact_id: str,
    ) -> Artifact | None:
        """按 ID 获取 Artifact。"""
        cls._validate_artifact_id(artifact_id)
        cls._ensure_parent_exists(project_id, conversation_id, simulation_case_id)
        registry = cls._load_registry(project_id, conversation_id, simulation_case_id)
        data = registry.get(artifact_id)
        if data is None:
            return None
        return Artifact.from_dict(data)

    @classmethod
    def list_artifacts(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        artifact_type: str | None = None,
    ) -> list[Artifact]:
        """列出 SimulationCase 的所有 Artifact，可按类型过滤。"""
        cls._ensure_parent_exists(project_id, conversation_id, simulation_case_id)
        registry = cls._load_registry(project_id, conversation_id, simulation_case_id)
        artifacts = [Artifact.from_dict(item) for item in registry.values()]
        if artifact_type is not None:
            artifacts = [
                artifact
                for artifact in artifacts
                if artifact.artifact_type == artifact_type
            ]
        return sorted(artifacts, key=lambda item: item.artifact_id)

    @classmethod
    def update_artifact(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        artifact_id: str,
        updates: dict[str, Any],
    ) -> Artifact | None:
        """更新 Artifact 登记信息。"""
        artifact = cls.get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if artifact is None:
            return None
        previous_status = artifact.lifecycle_status
        target_status = updates.get("lifecycle_status", previous_status)
        cls._validate_lifecycle_status(target_status)
        validate_artifact_transition(previous_status, target_status)
        for field_name in (
            "workflow_step_id",
            "name",
            "description",
            "artifact_type",
            "locations",
            "lifecycle_status",
            "source",
        ):
            if field_name in updates:
                setattr(artifact, field_name, updates[field_name])
        if "metadata" in updates:
            artifact.metadata.update(updates["metadata"])
        if "locations" in updates:
            cls._validate_locations(artifact.locations)
            artifact.metadata.update(build_local_content_metadata(artifact.locations))
        return cls.register_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact,
        )

    @classmethod
    def verify_artifact(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        artifact_id: str,
    ) -> dict[str, Any]:
        """对 Artifact 的本地位置做基础存在性验证。"""
        artifact = cls.get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if artifact is None:
            log_artifact_event(
                "verified",
                artifact_id,
                "unspecified",
                "not_found",
            )
            return {"verified": False, "reason": "artifact_not_found"}

        location_results: list[dict[str, Any]] = []
        for location in artifact.locations:
            location_type = location.get("kind")
            result: dict[str, Any] = {
                "location_type": location_type,
                "checked": False,
                "exists": None,
            }
            if location_type in {"local_file", "local_directory"}:
                path_value = location.get("path")
                result["path"] = path_value
                result["checked"] = True
                if path_value:
                    path = _filesystem_path(path_value)
                    exists = (
                        path.is_file()
                        if location_type == "local_file"
                        else path.is_dir()
                    )
                    result["exists"] = exists
                    result["is_file"] = path.is_file() if exists else False
                    result["is_directory"] = path.is_dir() if exists else False
                else:
                    result["exists"] = False
            elif location_type in {"remote_file", "remote_directory", "url"}:
                result["reason"] = "external_location_not_checked"
            else:
                result["reason"] = "unknown_location_type"
            location_results.append(result)

        checked_locations = [item for item in location_results if item["checked"]]
        all_local_locations_exist = bool(checked_locations) and all(
            bool(item["exists"]) for item in checked_locations
        )
        current_content = build_local_content_metadata(artifact.locations)
        expected_fingerprint = artifact.metadata.get("content_fingerprint")
        current_fingerprint = current_content.get("content_fingerprint")
        content_matches = (
            expected_fingerprint == current_fingerprint
            if expected_fingerprint
            else all_local_locations_exist
        )
        verified = all_local_locations_exist and content_matches
        verification = {
            "verified": verified,
            "artifact_id": artifact_id,
            "locations": location_results,
            "content_matches": content_matches,
            "expected_fingerprint": expected_fingerprint,
            "current_fingerprint": current_fingerprint,
        }
        log_artifact_event(
            "verified",
            artifact_id,
            artifact.artifact_type,
            "passed" if verified else "failed",
            location=_primary_location(artifact),
        )
        if checked_locations:
            target_status = "verified" if verified else "missing"
            metadata_update = {
                "last_verification": verification,
                "last_verified_at": datetime.now().isoformat(),
            }
            if not expected_fingerprint and verified:
                metadata_update.update(current_content)
            cls.update_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_id,
                {
                    "lifecycle_status": target_status,
                    "metadata": metadata_update,
                },
            )
            verification["lifecycle_status"] = target_status
        else:
            verification["lifecycle_status"] = artifact.lifecycle_status
        return verification

    @classmethod
    def publish_local_artifact(
        cls,
        project_id: str,
        conversation_id: str,
        simulation_case_id: str,
        artifact_id: str,
        source_paths: list[str | Path],
        *,
        name: str | None = None,
        description: str = "",
        artifact_type: str,
        workflow_step_id: str | None = None,
        source: dict[str, Any] | None = None,
        metadata: dict[str, Any] | None = None,
        category: str | None = None,
        restrict_sources_to_case: bool = True,
    ) -> Artifact:
        """把临时文件复制到唯一 Artifact 目录，再以不可覆盖方式发布。"""
        cls._validate_artifact_id(artifact_id)
        cls._ensure_parent_exists(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
        )
        if cls.get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        ) is not None:
            raise ValueError(f"artifact_id 已存在: {artifact_id}")
        if not source_paths:
            raise ValueError("发布 Artifact 至少需要一个源文件或目录。")

        resolved_category = category or artifact_type or "files"
        if not _ARTIFACT_CATEGORY_PATTERN.fullmatch(resolved_category):
            raise ValueError(
                "Artifact category 只能包含字母、数字、下划线、短横线和点，"
                "长度不超过 64。"
            )
        case_dir = StateManager._resolve(
            project_id,
            "conversations",
            conversation_id,
            "simulation_cases",
            simulation_case_id,
        ).resolve()
        resolved_sources = [Path(path).resolve() for path in source_paths]
        for path in resolved_sources:
            filesystem_source = _filesystem_path(path)
            if not filesystem_source.exists():
                raise FileNotFoundError(f"Artifact 源路径不存在: {path}")
            if restrict_sources_to_case:
                try:
                    path.relative_to(case_dir)
                except ValueError as exc:
                    raise ValueError(
                        f"生成型 Artifact 的源路径必须位于当前 SimulationCase: {path}"
                    ) from exc

        artifact_dir = cls.ensure_storage_dir(
            project_id,
            conversation_id,
            simulation_case_id,
            resolved_category,
            artifact_id,
        )
        if any(_filesystem_path(artifact_dir).iterdir()):
            raise FileExistsError(f"Artifact 存储目录不是空目录: {artifact_dir}")

        published_locations: list[dict[str, Any]] = []
        try:
            archive_metadata: dict[str, Any] = {}
            if artifact_type == "optimization_bundle":
                published_locations, archive_metadata = (
                    _publish_optimization_archive(
                        resolved_sources,
                        artifact_dir,
                    )
                )
            else:
                for path in resolved_sources:
                    destination = artifact_dir / path.name
                    filesystem_source = _filesystem_path(path)
                    filesystem_destination = _filesystem_path(destination)
                    if filesystem_destination.exists():
                        raise FileExistsError(
                            f"Artifact 内存在同名文件: {path.name}"
                        )
                    if filesystem_source.is_dir():
                        shutil.copytree(
                            str(filesystem_source),
                            str(filesystem_destination),
                        )
                        kind = "local_directory"
                    else:
                        shutil.copy2(
                            str(filesystem_source),
                            str(filesystem_destination),
                        )
                        kind = "local_file"
                    published_locations.append({
                        "kind": kind,
                        "path": str(destination),
                    })

            published_metadata = build_local_content_metadata(published_locations)
            invalid_images = [
                item
                for item in published_metadata.get("image_checks", [])
                if not item.get("readable") or not item.get("nonblank")
            ]
            if invalid_images:
                raise ValueError(f"图片结构检查失败: {invalid_images}")

            return cls.create_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_id,
                name=name,
                description=description,
                artifact_type=artifact_type,
                workflow_step_id=workflow_step_id,
                locations=published_locations,
                lifecycle_status="available",
                source=source,
                metadata={**(metadata or {}), **archive_metadata},
            )
        except Exception:
            shutil.rmtree(_filesystem_path(artifact_dir), ignore_errors=True)
            raise
