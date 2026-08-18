"""WRF namelist handoff facts for Runtime context injection."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from agent.runtime_core.lifecycle_context import RuntimeLifecycleState


# 判断当前 WorkflowStep 是否属于 WRF namelist 生成阶段。
def build_wrf_namelist_handoff(
    state: "RuntimeLifecycleState",
) -> dict[str, Any] | None:
    """Build a compact WRF namelist handoff when generation can continue."""
    if not (
        state.project_id
        and state.conversation_id
        and state.simulation_case_id
    ):
        return None

    try:
        from app.common.artifact import ArtifactManager
        from app.common.config_version import ConfigVersionManager
        from app.common.software_run import SoftwareRunManager
        from app.common.workflow_step import WorkflowStepManager
    except Exception:
        return None

    project_id = state.project_id
    conversation_id = state.conversation_id
    simulation_case_id = state.simulation_case_id

    workflow_step = None
    if state.workflow_step_id:
        try:
            workflow_step = WorkflowStepManager.get_workflow_step(
                project_id,
                conversation_id,
                simulation_case_id,
                state.workflow_step_id,
            )
        except Exception:
            workflow_step = None
    if workflow_step is not None and not _is_wrf_namelist_step(workflow_step):
        return None

    config_versions = []
    for config_version_id in _safe_ids(
        ConfigVersionManager.list_config_versions,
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
        if config_version is not None:
            config_versions.append(config_version)

    wps_configs = [
        item
        for item in config_versions
        if item.config_type == "wps_namelist"
        and item.lifecycle_status in {"active", "validated"}
    ]
    wrf_configs = [
        item
        for item in config_versions
        if item.config_type == "wrf_namelist"
        and item.lifecycle_status not in {"rejected", "superseded"}
    ]
    active_wps = _latest_by_created_at(wps_configs)
    existing_wrf = _latest_by_created_at(wrf_configs)
    if active_wps is None:
        return None

    wps_run = _latest_completed_wps_only_run(
        SoftwareRunManager,
        project_id,
        conversation_id,
        simulation_case_id,
    )
    if wps_run is None:
        return None

    metadata = wps_run.metadata or {}
    met_em_metadata = metadata.get("met_em_metadata")
    staged_aux = metadata.get("staged_auxiliary_inputs")
    radar_artifact_ids = list(metadata.get("auto_bound_radar_artifact_ids") or [])
    radar_artifacts = []
    for artifact_id in radar_artifact_ids[:5]:
        artifact = ArtifactManager.get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if artifact is None:
            continue
        radar_artifacts.append({
            "artifact_id": artifact.artifact_id,
            "artifact_type": artifact.artifact_type,
            "name": artifact.name,
            "locations": _short_locations(artifact.locations),
            "metadata": _limited_metadata(artifact.metadata),
        })

    handoff: dict[str, Any] = {
        "kind": "wrf_namelist_generation_handoff",
        "workflow_step_id": state.workflow_step_id,
        "active_wps_config_version_id": active_wps.config_version_id,
        "existing_wrf_config_version_id": (
            existing_wrf.config_version_id if existing_wrf is not None else None
        ),
        "completed_wps_only_software_run_id": wps_run.software_run_id,
        "met_em_count": metadata.get("met_em_count"),
        "met_em_metadata": _compact_met_em_metadata(met_em_metadata),
        "remote_run_dir": metadata.get("remote_run_dir"),
        "remote_dirs": metadata.get("remote_dirs"),
        "staged_auxiliary_input_count": (
            len(staged_aux) if isinstance(staged_aux, list) else 0
        ),
        "staged_auxiliary_input_examples": _compact_staged_auxiliary_inputs(
            staged_aux,
        ),
        "radar_artifact_ids": radar_artifact_ids,
        "radar_artifacts": radar_artifacts,
    }

    if existing_wrf is None:
        if met_em_metadata:
            handoff["required_next_action"] = (
                "Generate full namelist.input now and call "
                "save_namelist_config(wrf_content=..., "
                f"parent_wps_config_version_id='{active_wps.config_version_id}')."
            )
            handoff["prohibited_actions"] = [
                "Do not repeat WPS-only.",
                "Do not re-read met_em dimensions.",
                "Do not re-read templates, FDDA references, or experience files unless a validation error names a specific missing fact.",
                "Do not search for more confidence-only evidence before saving namelist.input.",
            ]
        else:
            handoff["required_next_action"] = (
                "Recover missing met_em_metadata once from the completed WPS-only "
                "run, then immediately save namelist.input. Do not repeat broad "
                "template or experience-file reading."
            )
            handoff["prohibited_actions"] = [
                "Do not repeat WPS-only.",
                "Do not search templates or experience files before the one missing met_em metadata check.",
            ]
    else:
        handoff["required_next_action"] = (
            "Do not regenerate namelist.input unless validation rejected the current WRF ConfigVersion. Continue with validation or execution."
        )
        handoff["prohibited_actions"] = [
            "Do not overwrite or replace the existing WRF ConfigVersion.",
            "Do not repeat WPS-only.",
        ]

    generation_summary = str((active_wps.metadata or {}).get("generation_summary") or "")
    if generation_summary:
        handoff["active_wps_generation_summary"] = _shorten(
            generation_summary,
            1200,
        )
    return handoff


# 安全调用 manager 的 list 方法，失败时返回空列表。
def _safe_ids(func: Any, *args: Any) -> list[str]:
    """Call a manager list method without letting context injection fail."""
    try:
        return list(func(*args))
    except Exception:
        return []


# 判断 step 文本或 skill_refs 是否指向 WRF namelist 生成。
def _is_wrf_namelist_step(step: Any) -> bool:
    """Return True when a WorkflowStep is the WRF namelist generation step."""
    values = [
        str(getattr(step, "title", "") or ""),
        str(getattr(step, "description", "") or ""),
        *[str(item) for item in (getattr(step, "skill_refs", []) or [])],
    ]
    text = " ".join(values).lower()
    return "wrf-namelist-generation" in text or (
        "wrf" in text and "namelist" in text
    )


# 根据 created_at 获取最新对象。
def _latest_by_created_at(items: list[Any]) -> Any | None:
    """Return the newest lifecycle object by created_at then id."""
    if not items:
        return None
    return sorted(
        items,
        key=lambda item: (
            str(getattr(item, "created_at", "") or ""),
            str(getattr(item, "config_version_id", "") or ""),
        ),
    )[-1]


# 找到最新完成的 WPS-only 软件运行。
def _latest_completed_wps_only_run(
    manager: Any,
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
) -> Any | None:
    """Return the newest completed WRF run whose metadata mode is wps_only."""
    runs = []
    for software_run_id in _safe_ids(
        manager.list_software_runs,
        project_id,
        conversation_id,
        simulation_case_id,
    ):
        software_run = manager.get_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
        )
        if software_run is None:
            continue
        metadata = software_run.metadata or {}
        if (
            str(software_run.software_name).upper() == "WRF"
            and software_run.lifecycle_status == "completed"
            and metadata.get("mode") == "wps_only"
        ):
            runs.append(software_run)
    if not runs:
        return None
    return sorted(
        runs,
        key=lambda item: (
            str(getattr(item, "completed_at", "") or ""),
            str(getattr(item, "software_run_id", "") or ""),
        ),
    )[-1]


# 压缩 met_em 元数据，只保留后续 namelist.input 需要的字段。
def _compact_met_em_metadata(value: Any) -> dict[str, Any] | None:
    """Keep only the met_em facts needed for namelist.input generation."""
    if not isinstance(value, dict):
        return None
    domains = {}
    for domain, item in list((value.get("domains") or {}).items())[:8]:
        if not isinstance(item, dict):
            continue
        domains[domain] = {
            "file_count": item.get("file_count"),
            "first_time": item.get("first_time"),
            "last_time": item.get("last_time"),
            "dimensions": item.get("dimensions"),
        }
    return {
        "met_em_count": value.get("met_em_count"),
        "wps_dir": value.get("wps_dir"),
        "num_metgrid_levels": value.get("num_metgrid_levels"),
        "num_metgrid_soil_levels": value.get("num_metgrid_soil_levels"),
        "domains": domains,
    }


# 压缩 staged obs 文件映射，避免把几十个路径塞入 prompt。
def _compact_staged_auxiliary_inputs(value: Any) -> list[dict[str, Any]]:
    """Return a small sample of staged auxiliary input path mappings."""
    if not isinstance(value, list):
        return []
    result = []
    for item in value[:5]:
        if not isinstance(item, dict):
            continue
        result.append({
            "artifact_id": item.get("artifact_id"),
            "source_path": item.get("source_path"),
            "staged_path": item.get("staged_path"),
        })
    return result


# 压缩 Artifact 位置。
def _short_locations(locations: Any) -> list[dict[str, Any]]:
    """Return compact artifact locations for LLM context."""
    if not isinstance(locations, list):
        return []
    result = []
    for item in locations[:5]:
        if isinstance(item, dict):
            result.append({
                "kind": item.get("kind"),
                "path": item.get("path"),
                "url": item.get("url"),
                "uri": item.get("uri"),
            })
    return result


# 压缩自由 metadata。
def _limited_metadata(metadata: Any) -> dict[str, Any]:
    """Return shallow artifact metadata without large manifests."""
    if not isinstance(metadata, dict):
        return {}
    allowed = {
        "file_count",
        "station_count",
        "profile_count",
        "time_start",
        "time_end",
        "start_time",
        "end_time",
        "duration_hours",
        "content_fingerprint",
    }
    return {key: metadata[key] for key in allowed if key in metadata}


# 缩短长文本。
def _shorten(value: str, limit: int) -> str:
    """Return value clipped in the middle."""
    if len(value) <= limit:
        return value
    keep = max(100, limit // 2)
    return value[:keep] + "\n...[omitted]...\n" + value[-keep:]
