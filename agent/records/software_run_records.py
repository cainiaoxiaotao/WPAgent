"""SoftwareRun record helpers used by WRF and PALM tools."""

from __future__ import annotations

from datetime import datetime
import hashlib
from pathlib import Path
from secrets import token_hex
import shutil
from typing import Any

from app.common.artifact import ArtifactManager
from app.common.config_version import ConfigVersionManager
from app.common.external_ref import ExternalRefManager
from app.common.models import Artifact, SoftwareRun
from app.common.software_run import SoftwareRunManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager

from agent.records.simulation_records import list_artifacts, register_artifact


_SAFE_STAGED_PATH_LENGTH = 240


# 生成当前时间字符串，写入 started_at 或 completed_at。
def _now() -> str:
    return datetime.now().isoformat()


# 生成精确到秒的时间字符串，用于统一生成带时间的 ID。
def _timestamp() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S")


# 生成一个短随机串，让同一天内创建的 ID 不容易重复。
def _short_random() -> str:
    return token_hex(3)


# 按统一规则生成 ID，格式为 {prefix}_{yyyymmdd_HHMMSS}_{short_random}。
def _new_id(prefix: str) -> str:
    return f"{prefix}_{_timestamp()}_{_short_random()}"


# 生成一个 SoftwareRun ID。
def new_software_run_id() -> str:
    return _new_id("swrun")


# 检查 SoftwareRun 归属所需生命周期 ID 是否齐全。
def require_software_run_parent_ids(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
) -> None:
    missing = [
        name
        for name, value in (
            ("project_id", project_id),
            ("conversation_id", conversation_id),
            ("simulation_case_id", simulation_case_id),
            ("workflow_step_id", workflow_step_id),
        )
        if not value
    ]
    if missing:
        raise ValueError(
            "软件运行工具需要明确的生命周期归属，缺少: " + ", ".join(missing)
        )


# 读取一个 SoftwareRun 记录。
def get_software_run(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
) -> SoftwareRun | None:
    return SoftwareRunManager.get_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
    )


# 列出当前 SimulationCase 下的全部 SoftwareRun。
def list_software_runs(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> list[SoftwareRun]:
    runs: list[SoftwareRun] = []
    for software_run_id in SoftwareRunManager.list_software_runs(
        project_id,
        conversation_id,
        simulation_case_id,
    ):
        run = get_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
        )
        if run is not None:
            runs.append(run)
    return runs


# 计算某个软件在当前 SimulationCase 下的下一个内部运行编号。
def next_internal_run_index(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_name: str,
) -> int:
    indexes: list[int] = []
    for run in list_software_runs(project_id, conversation_id, simulation_case_id):
        if run.software_name != software_name:
            continue
        value = run.metadata.get("internal_run_index")
        if isinstance(value, int):
            indexes.append(value)
        elif isinstance(value, str) and value.isdigit():
            indexes.append(int(value))
    return (max(indexes) + 1) if indexes else 1


# 读取或创建 SoftwareRun，并确保 metadata 中有内部运行编号。
def ensure_software_run(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    software_name: str,
    *,
    software_run_id: str = "",
    internal_run_index: int = 0,
    description: str = "",
    config_version_ids: list[str] | None = None,
    input_artifact_ids: list[str] | None = None,
    metadata: dict[str, Any] | None = None,
) -> SoftwareRun:
    require_software_run_parent_ids(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )

    existing = (
        get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
        if software_run_id
        else None
    )
    if existing is not None:
        if existing.workflow_step_id != workflow_step_id:
            raise ValueError("software_run_id 已属于其它 WorkflowStep。")
        if existing.software_name != software_name:
            raise ValueError("software_run_id 已属于其它软件。")
        if existing.lifecycle_status in {"completed", "failed", "cancelled"}:
            raise ValueError(
                f"SoftwareRun 已进入终态 {existing.lifecycle_status}；重试必须创建新的 software_run_id。"
            )
        if not existing.metadata.get("internal_run_index"):
            resolved_index = internal_run_index or next_internal_run_index(
                project_id,
                conversation_id,
                simulation_case_id,
                software_name,
            )
            updated = SoftwareRunManager.update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                existing.software_run_id,
                {"metadata": {"internal_run_index": resolved_index}},
            )
            return updated or existing
        return existing

    resolved_index = internal_run_index or next_internal_run_index(
        project_id,
        conversation_id,
        simulation_case_id,
        software_name,
    )
    return SoftwareRunManager.create_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        software_run_id or new_software_run_id(),
        software_name,
        metadata={
            **(metadata or {}),
            "internal_run_index": resolved_index,
        },
        description=description,
        lifecycle_status="pending",
        config_version_ids=config_version_ids,
        input_artifact_ids=input_artifact_ids,
    )


# 返回 SoftwareRun 的内部运行编号。
def internal_run_index(run: SoftwareRun) -> int:
    value = run.metadata.get("internal_run_index")
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    raise ValueError(f"SoftwareRun 缺少 internal_run_index: {run.software_run_id}")


# 更新 SoftwareRun 状态和 metadata。
def update_software_run(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    *,
    lifecycle_status: str | None = None,
    metadata: dict[str, Any] | None = None,
    config_version_ids: list[str] | None = None,
    input_artifact_ids: list[str] | None = None,
    output_artifact_ids: list[str] | None = None,
    log_artifact_ids: list[str] | None = None,
    external_ref_ids: list[str] | None = None,
) -> SoftwareRun | None:
    updates: dict[str, Any] = {}
    if lifecycle_status:
        updates["lifecycle_status"] = lifecycle_status
        if lifecycle_status == "running":
            updates["started_at"] = _now()
        if lifecycle_status in {"completed", "failed", "cancelled"}:
            updates["completed_at"] = _now()
    if metadata is not None:
        updates["metadata"] = metadata
    if config_version_ids is not None:
        updates["config_version_ids"] = config_version_ids
    if input_artifact_ids is not None:
        updates["input_artifact_ids"] = input_artifact_ids
    if output_artifact_ids is not None:
        updates["output_artifact_ids"] = output_artifact_ids
    if log_artifact_ids is not None:
        updates["log_artifact_ids"] = log_artifact_ids
    if external_ref_ids is not None:
        updates["external_ref_ids"] = external_ref_ids
    return SoftwareRunManager.update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
        updates,
    )


# 查找指定类型且已激活的 ConfigVersion。
def active_config_versions(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    required_config_types: list[str],
) -> list[Any]:
    """返回每种必需配置的唯一 active 版本；缺失或重复时立即报错。"""
    found: dict[str, list[Any]] = {config_type: [] for config_type in required_config_types}
    for config_version_id in ConfigVersionManager.list_config_versions(
        project_id,
        conversation_id,
        simulation_case_id,
    ):
        config_version = ConfigVersionManager.get_config_version(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
        if (
            config_version is not None
            and config_version.config_type in found
            and config_version.lifecycle_status == "active"
        ):
            found[config_version.config_type].append(config_version)

    resolved: list[Any] = []
    for config_type in required_config_types:
        matches = found[config_type]
        if len(matches) != 1:
            raise ValueError(
                f"运行前必须有且只有一个 active 的 {config_type} ConfigVersion；"
                f"当前数量: {len(matches)}"
            )
        resolved.append(matches[0])
    return resolved


# 将 ConfigVersion 的真实文件复制到本次 SoftwareRun 的独立输入目录。
def _stage_config_artifacts(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    config_versions: list[Any],
) -> tuple[Path, list[str]]:
    """生成一次运行使用的只读配置快照，并返回配置 Artifact ID。"""
    config_dir = default_software_run_artifact_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
    ) / "inputs" / "config"
    config_dir.mkdir(parents=True, exist_ok=True)

    artifact_ids: list[str] = []
    for config_version in config_versions:
        for artifact_id in config_version.config_artifact_ids:
            artifact = ArtifactManager.get_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_id,
            )
            if artifact is None:
                raise ValueError(f"ConfigVersion 引用的 Artifact 不存在: {artifact_id}")
            copied = False
            for location in artifact.locations:
                if location.get("kind") not in {"local_file", "local_directory"}:
                    continue
                source_path = Path(str(location.get("path") or ""))
                if location.get("kind") == "local_file" and source_path.is_file():
                    shutil.copy2(source_path, config_dir / source_path.name)
                    copied = True
                elif location.get("kind") == "local_directory" and source_path.is_dir():
                    for child in source_path.rglob("*"):
                        if not child.is_file():
                            continue
                        destination = config_dir / child.relative_to(source_path)
                        destination.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(child, destination)
                        copied = True
            if not copied:
                raise ValueError(
                    f"ConfigVersion 的 Artifact 没有可用本地文件: {artifact_id}"
                )
            artifact_ids.append(artifact_id)
    return config_dir, list(dict.fromkeys(artifact_ids))


# 为运行快照中的辅助输入选择安全且稳定的目标文件名。
def _staged_auxiliary_destination(
    config_dir: Path,
    artifact_id: str,
    source_path: Path,
) -> Path:
    """路径过长时缩短暂存文件名，Artifact 中的原始路径保持不变。"""
    destination = config_dir / source_path.name
    if len(str(destination.absolute())) <= _SAFE_STAGED_PATH_LENGTH:
        return destination

    digest_source = f"{artifact_id}:{source_path.absolute()}"
    digest = hashlib.sha1(digest_source.encode("utf-8")).hexdigest()[:12]
    prefix = "obs" if source_path.suffix.lower() == ".obs" else "input"
    return config_dir / f"{prefix}_{digest}{source_path.suffix.lower()}"


# 将运行前必须与配置同目录出现的观测文件复制到配置快照目录。
def _stage_auxiliary_config_inputs(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    config_dir: Path,
    input_artifact_ids: list[str],
) -> list[dict[str, str]]:
    """只复制小型观测配置输入，并返回原始文件到暂存文件的映射。"""
    staged_inputs: list[dict[str, str]] = []
    for artifact_id in input_artifact_ids:
        artifact = ArtifactManager.get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if artifact is None:
            raise ValueError(f"input artifact 不存在: {artifact_id}")
        for location in artifact.locations:
            if location.get("kind") != "local_file":
                continue
            source_path = Path(str(location.get("path") or ""))
            is_observation_input = (
                artifact.artifact_type in {"radar_obs", "wrf_obs", "obs_domain"}
                or source_path.suffix.lower() == ".obs"
                or source_path.name.startswith("OBS_DOMAIN")
            )
            if is_observation_input and source_path.is_file():
                destination = _staged_auxiliary_destination(
                    config_dir,
                    artifact_id,
                    source_path,
                )
                shutil.copy2(source_path, destination)
                staged_inputs.append({
                    "artifact_id": artifact_id,
                    "source_path": str(source_path),
                    "staged_path": str(destination),
                })
    return staged_inputs


# 找出当前案例可用于 WRF FDDA 的已登记雷达观测产物。
def _registered_radar_observation_artifact_ids(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> list[str]:
    """返回当前案例最新且仍存在的 radar_obs Artifact ID。"""
    candidates: list[Artifact] = []
    for artifact in list_artifacts(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_type="radar_obs",
    ):
        if artifact.lifecycle_status not in {"available", "verified"}:
            continue
        has_obs_file = any(
            location.get("kind") == "local_file"
            and str(location.get("path") or "").lower().endswith(".obs")
            and Path(str(location.get("path") or "")).is_file()
            for location in artifact.locations
        )
        if has_obs_file:
            candidates.append(artifact)
    if not candidates:
        return []
    latest = max(candidates, key=lambda artifact: artifact.created_at)
    return [latest.artifact_id]


# 为 SoftwareRun 绑定 active ConfigVersion、配置文件和其它输入 Artifact。
def bind_software_run_inputs(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    *,
    required_config_types: list[str],
    input_artifact_ids: list[str] | None = None,
) -> tuple[SoftwareRun, str]:
    """把运行真正使用的配置和输入写回 SoftwareRun 与 WorkflowStep。"""
    run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if run is None:
        raise ValueError(f"SoftwareRun 不存在: {software_run_id}")
    explicit_input_artifact_ids = list(input_artifact_ids or [])
    auto_radar_artifact_ids = _registered_radar_observation_artifact_ids(
        project_id,
        conversation_id,
        simulation_case_id,
    )
    resolved_input_artifact_ids = list(dict.fromkeys([
        *explicit_input_artifact_ids,
        *auto_radar_artifact_ids,
    ]))
    config_versions = active_config_versions(
        project_id,
        conversation_id,
        simulation_case_id,
        required_config_types,
    )
    config_dir, config_artifact_ids = _stage_config_artifacts(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
        config_versions,
    )
    staged_auxiliary_inputs = _stage_auxiliary_config_inputs(
        project_id,
        conversation_id,
        simulation_case_id,
        config_dir,
        resolved_input_artifact_ids,
    )
    all_input_artifact_ids = list(dict.fromkeys([
        *config_artifact_ids,
        *resolved_input_artifact_ids,
    ]))
    updated = update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
        config_version_ids=[item.config_version_id for item in config_versions],
        input_artifact_ids=all_input_artifact_ids,
        metadata={
            "staged_config_dir": str(config_dir),
            "auto_bound_radar_artifact_ids": auto_radar_artifact_ids,
            "staged_auxiliary_inputs": staged_auxiliary_inputs,
        },
    )
    if updated is None:
        raise ValueError(f"SoftwareRun 更新失败: {software_run_id}")

    step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        updated.workflow_step_id,
    )
    if step is not None:
        WorkflowStepManager.update_workflow_step(
            project_id,
            conversation_id,
            simulation_case_id,
            step.workflow_step_id,
            {
                "input_artifact_ids": list(dict.fromkeys([
                    *step.input_artifact_ids,
                    *all_input_artifact_ids,
                ]))
            },
        )
    return updated, str(config_dir)


# 创建或复用本次 SoftwareRun 的外部执行引用，并写回运行记录。
def register_software_run_external_ref(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    *,
    ref_type: str,
    provider: str,
    external_id: str = "",
    uri: str = "",
    description: str = "",
    metadata: dict[str, Any] | None = None,
) -> str:
    """记录远程目录、调度任务或其它外部对象，并关联 SoftwareRun。"""
    run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if run is None:
        raise ValueError(f"SoftwareRun 不存在: {software_run_id}")
    for external_ref_id in run.external_ref_ids:
        existing = ExternalRefManager.get_external_ref(
            project_id,
            conversation_id,
            simulation_case_id,
            external_ref_id,
        )
        if (
            existing is not None
            and existing.ref_type == ref_type
            and existing.provider == provider
            and existing.external_id == (external_id or None)
            and existing.uri == (uri or None)
        ):
            return existing.external_ref_id

    external_ref = ExternalRefManager.create_external_ref(
        project_id,
        conversation_id,
        simulation_case_id,
        _new_id("eref"),
        ref_type=ref_type,
        provider=provider,
        external_id=external_id or None,
        uri=uri or None,
        description=description,
        metadata=metadata or {},
    )
    update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
        external_ref_ids=[*run.external_ref_ids, external_ref.external_ref_id],
    )
    return external_ref.external_ref_id


# 当前 SimulationCase 下 SoftwareRun 的默认本地工作目录。
def default_software_run_artifact_dir(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
) -> Path:
    """返回一次软件运行的本地文件目录。

    这里刻意使用较短的 `runs/{software_run_id}`，避免 Windows 默认 260 字符
    路径限制导致 namelist、日志或输出文件复制失败。
    """
    return (
        StateManager.projects_root()
        / project_id
        / "conversations"
        / conversation_id
        / "simulation_cases"
        / simulation_case_id
        / "runs"
        / software_run_id
    )


# 为一次软件运行登记输出目录 Artifact，并回写到 SoftwareRun。
def register_software_run_output_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    *,
    workflow_step_id: str | None = None,
    name: str = "",
    description: str = "",
    artifact_type: str = "software_run_output",
    local_path: str = "",
    remote_path: str = "",
    local_file_path: str = "",
    remote_file_path: str = "",
    metadata: dict[str, Any] | None = None,
) -> Artifact:
    """Register the exact files or directories produced by one SoftwareRun."""
    locations: list[dict[str, Any]] = []
    resolved_metadata = dict(metadata or {})
    directory_locations: list[dict[str, Any]] = []
    has_file_location = bool(local_file_path or remote_file_path)
    if local_file_path:
        locations.append({"kind": "local_file", "path": local_file_path})
    if remote_file_path:
        locations.append({"kind": "remote_file", "path": remote_file_path})
    if local_path:
        target = {"kind": "local_directory", "path": local_path}
        if has_file_location:
            directory_locations.append(target)
        else:
            locations.append(target)
    if remote_path:
        target = {"kind": "remote_directory", "path": remote_path}
        if has_file_location:
            directory_locations.append(target)
        else:
            locations.append(target)
    if directory_locations:
        resolved_metadata["directory_locations"] = directory_locations

    run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if run is not None:
        for artifact_id in run.output_artifact_ids:
            existing = ArtifactManager.get_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_id,
            )
            if (
                existing is not None
                and existing.artifact_type == artifact_type
                and existing.source.get("software_run_id") == software_run_id
                and existing.lifecycle_status != "archived"
            ):
                merged_locations = list(existing.locations)
                for location in locations:
                    if location not in merged_locations:
                        merged_locations.append(location)
                updated = ArtifactManager.update_artifact(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    artifact_id,
                    {
                        "locations": merged_locations,
                        "lifecycle_status": (
                            "verified"
                            if existing.lifecycle_status == "verified"
                            else "available"
                        ),
                        "metadata": resolved_metadata,
                    },
                )
                if updated is not None:
                    return updated

    artifact = register_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        name=name or f"{software_run_id} output",
        description=description,
        artifact_type=artifact_type,
        workflow_step_id=workflow_step_id,
        locations=locations,
        lifecycle_status="available",
        source={"software_run_id": software_run_id},
        metadata=resolved_metadata,
    )

    run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if run is not None and artifact.artifact_id not in run.output_artifact_ids:
        update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
            output_artifact_ids=[*run.output_artifact_ids, artifact.artifact_id],
        )
    return artifact


# 为一次 SoftwareRun 登记日志 Artifact，并写入 log_artifact_ids。
def register_software_run_log_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    *,
    workflow_step_id: str,
    software_name: str,
    remote_paths: list[str],
) -> Artifact | None:
    """把 provider 返回的远程日志路径登记为可追踪日志产物。"""
    paths = list(dict.fromkeys(path for path in remote_paths if path))
    if not paths:
        return None
    artifact = register_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        name=f"{software_name} logs for {software_run_id}",
        description=f"{software_name} 软件运行日志。",
        artifact_type=f"{software_name.lower()}_log",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "remote_file", "path": path} for path in paths],
        lifecycle_status="available",
        source={"software_run_id": software_run_id},
    )
    run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if run is not None and artifact.artifact_id not in run.log_artifact_ids:
        update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
            log_artifact_ids=[*run.log_artifact_ids, artifact.artifact_id],
        )
    return artifact
