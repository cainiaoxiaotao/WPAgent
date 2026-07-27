"""Artifact 查询与不可变内容访问服务。"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.common.artifact import ArtifactManager
from app.common.models import Artifact
from app.common.state import StateManager


# 计算 API 即将返回的小型发布文件哈希，防止同大小覆盖绕过清单检查。
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


# 生成前端访问某个 Artifact 文件的稳定 URL。
def artifact_content_url(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_id: str,
    *,
    location_index: int = 0,
    relative_path: str = "",
) -> str:
    base = (
        f"/api/projects/{quote(project_id, safe='')}/conversations/"
        f"{quote(conversation_id, safe='')}/simulation-cases/"
        f"{quote(simulation_case_id, safe='')}/artifacts/"
        f"{quote(artifact_id, safe='')}/content"
    )
    query = f"location_index={location_index}"
    if relative_path:
        query += f"&file={quote(relative_path, safe='')}"
    return f"{base}?{query}"


# 返回 Artifact 元数据，并补充每个本地文件对应的前端访问 URL。
def get_artifact_payload(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_id: str,
) -> dict[str, Any]:
    artifact = ArtifactManager.get_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id,
    )
    if artifact is None:
        raise KeyError(artifact_id)
    payload = artifact.to_dict()
    payload["content_urls"] = _content_urls(artifact)
    return payload


# 根据 Artifact 登记的位置生成所有可访问文件 URL。
def _content_urls(artifact: Artifact) -> list[dict[str, Any]]:
    urls: list[dict[str, Any]] = []
    manifest = artifact.metadata.get("manifest", [])
    for entry in manifest if isinstance(manifest, list) else []:
        location_index = int(entry.get("location_index", 0))
        relative_path = str(entry.get("relative_path") or "")
        location = (
            artifact.locations[location_index]
            if 0 <= location_index < len(artifact.locations)
            else {}
        )
        if location.get("kind") not in {"local_file", "local_directory"}:
            continue
        urls.append({
            "location_index": location_index,
            "relative_path": relative_path,
            "mime_type": artifact.metadata.get("mime_type"),
            "size_bytes": entry.get("size_bytes"),
            "sha256": entry.get("sha256"),
            "url": artifact_content_url(
                artifact.project_id,
                artifact.conversation_id,
                artifact.simulation_case_id,
                artifact.artifact_id,
                location_index=location_index,
                relative_path=(
                    relative_path
                    if location.get("kind") == "local_directory"
                    else ""
                ),
            ),
        })
    return urls


# 把一个 Artifact 内容请求解析为受控的本地文件。
def resolve_artifact_file(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_id: str,
    *,
    location_index: int,
    relative_path: str,
) -> tuple[Artifact, Path, str | None]:
    artifact = ArtifactManager.get_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id,
    )
    if artifact is None:
        raise KeyError(artifact_id)
    if not 0 <= location_index < len(artifact.locations):
        raise ValueError("location_index 超出 Artifact.locations 范围。")

    location = artifact.locations[location_index]
    kind = location.get("kind")
    if kind not in {"local_file", "local_directory"}:
        raise ValueError("当前 Artifact location 不是可访问的本地内容。")
    location_path = Path(str(location.get("path") or "")).resolve()
    managed_root = StateManager._resolve(
        project_id,
        "conversations",
        conversation_id,
        "simulation_cases",
        simulation_case_id,
        "artifacts",
    ).resolve()
    try:
        location_path.relative_to(managed_root)
    except ValueError as exc:
        raise ValueError("只允许通过 API 访问 Artifact 受控目录中的文件。") from exc

    if kind == "local_file":
        if relative_path:
            raise ValueError("local_file Artifact 不接受 file 参数。")
        resolved_path = location_path
        manifest_relative_path = location_path.name
    else:
        if not relative_path:
            raise ValueError("local_directory Artifact 必须指定 file 参数。")
        resolved_path = (location_path / relative_path).resolve()
        try:
            resolved_path.relative_to(location_path)
        except ValueError as exc:
            raise ValueError("Artifact file 路径逃逸。") from exc
        manifest_relative_path = Path(relative_path).as_posix()

    if not resolved_path.is_file():
        raise FileNotFoundError(str(resolved_path))

    expected_hash: str | None = None
    manifest = artifact.metadata.get("manifest", [])
    for entry in manifest if isinstance(manifest, list) else []:
        if (
            int(entry.get("location_index", -1)) == location_index
            and str(entry.get("relative_path") or "") == manifest_relative_path
        ):
            expected_hash = entry.get("sha256")
            expected_size = entry.get("size_bytes")
            if expected_size is not None and resolved_path.stat().st_size != expected_size:
                raise ValueError("Artifact 文件大小已改变，拒绝展示被覆盖的内容。")
            if expected_hash and _sha256(resolved_path) != expected_hash:
                raise ValueError("Artifact 文件内容已改变，拒绝展示被覆盖的内容。")
            break
    else:
        raise ValueError("请求文件不在 Artifact 发布清单中。")
    return artifact, resolved_path, expected_hash
