"""WRF 相关工具 — 模拟执行、指标提取、护栏检查、图表生成。"""

from __future__ import annotations

import json
import re
import shlex
import time
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool, info, warn, detail as _detail
from agent.events import emit
from agent.records.software_run_records import (
    bind_software_run_inputs,
    default_software_run_artifact_dir,
    ensure_software_run,
    get_software_run,
    internal_run_index,
    list_software_runs,
    register_software_run_external_ref,
    register_software_run_log_artifact,
    register_software_run_output_artifact,
    update_software_run,
)
from agent.records.simulation_records import (
    activate_config_version,
    begin_config_version_validation,
    config_version_artifact_dir,
    create_config_version,
    get_config_version,
    latest_config_dir,
    list_workflow_steps,
    new_artifact_id,
    new_config_version_id,
    record_config_version_validation,
    register_artifact,
    update_workflow_step_status,
)
from app.common.simulation_case import SimulationCaseManager
from app.common.state import StateManager
from app.common.workflow_step import WorkflowStepManager

_V4_ROOT = Path(__file__).resolve().parents[3]
"""项目根目录（V4/）"""

# 返回一个 SimulationCase 下默认保存配置版本文件的目录。
def _default_config_version_dir(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    config_type: str,
    config_version_id: str,
) -> Path:
    return config_version_artifact_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        config_type,
        config_version_id,
    )


# 将一组配置文件登记为 Artifact，并创建对应的 ConfigVersion 记录。
def _register_config_artifact_and_version(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    *,
    config_version_id: str,
    parent_config_version_id: str | None,
    artifact_id: str,
    name: str,
    config_type: str,
    artifact_type: str,
    files: list[Path],
    source_tool: str,
    metadata: dict | None = None,
) -> tuple[str, str]:
    artifact = register_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id=artifact_id or None,
        name=name,
        artifact_type=artifact_type,
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(path)} for path in files],
        lifecycle_status="available",
        source={"tool": source_tool},
        metadata=metadata or {},
    )
    config_version = create_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        config_version_id=config_version_id,
        config_type=config_type,
        parent_config_version_id=parent_config_version_id,
        name=name,
        lifecycle_status="draft",
        config_artifact_ids=[artifact.artifact_id],
        metadata={"artifact_type": artifact_type, **(metadata or {})},
    )
    return artifact.artifact_id, config_version.config_version_id

# generate_namelist 已知参数集合（用于输入验证，拒绝未知参数）
_KNOWN_NAMELIST_KEYS = {
    "max_dom", "dx", "dy", "e_we", "e_sn", "e_vert",
    "start_year", "start_month", "start_day", "start_hour",
    "end_year", "end_month", "end_day", "end_hour",
    "parent_grid_ratio", "i_parent_start", "j_parent_start",
    "history_interval", "frames_per_outfile",
    "run_days", "run_hours", "run_minutes", "run_seconds",
    "interval_seconds", "p_top_requested", "num_metgrid_levels",
    "num_metgrid_soil_levels",
    "mp_physics", "cu_physics", "ra_lw_physics", "ra_sw_physics",
    "bl_pbl_physics", "sf_sfclay_physics", "sf_surface_physics",
    "radt", "bldt", "cudt",
    "icloud", "num_land_cat", "sf_urban_physics", "chem_opt",
    "isfflx", "ifsnow", "surface_input_source", "shcu_physics",
    "mp_zero_out", "cu_rad_feedback", "sf_ocean_physics",
    "diff_opt", "km_opt", "diff_6th_opt", "diff_6th_factor",
    "base_temp", "damp_opt", "zdamp", "dampcoef",
    "khdif", "kvdif", "non_hydrostatic",
    "moist_adv_opt", "scalar_adv_opt",
    "spec_bdy_width",
    "obs_nudge_opt", "max_obs", "fdda_start", "fdda_end",
    "obs_nudge_wind", "obs_coef_wind", "obs_nudge_temp", "obs_nudge_mois",
    "obs_rinxy", "obs_rinsig", "obs_twindo", "obs_ionf",
    "auxinput11_interval", "auxinput11_end_h", "io_form_auxinput11",
    "obs_ipf_in4dob", "obs_ipf_errob", "obs_ipf_nudob",
    "nio_tasks_per_group", "nio_groups",
    "io_form_history", "io_form_restart", "io_form_input", "io_form_boundary",
    "dzbot", "dzstretch_s",
    "map_proj", "ref_lat", "ref_lon", "truelat1", "truelat2", "stand_lon",
    "geog_data_path", "geog_data_res",
    "feedback", "smooth_option",
    "time_step",
    "vert_refine_method",
    "center_lat",
    "center_lon",
}

_REQUIRED_NAMELIST_KEYS = {
    "max_dom",
    "start_year", "start_month", "start_day", "start_hour",
    "end_year", "end_month", "end_day", "end_hour",
}

_MAX_CONSECUTIVE_REAL_FAILURES = 10


def _active_obs_domains(namelist_text: str) -> list[int]:
    """Return one-based domains whose ``obs_nudge_opt`` value is non-zero."""
    match = re.search(r"obs_nudge_opt\s*=\s*([^/\n]+)", namelist_text, re.IGNORECASE)
    if not match:
        return []
    values = re.findall(r"[-+]?\d+", match.group(1))
    return [index for index, value in enumerate(values, 1) if int(value) != 0]


def _valid_remote_id(value: str) -> bool:
    """检查 ID 是否可安全拼入远程目录。"""
    return bool(value and re.fullmatch(r"[A-Za-z0-9_.-]+", value))


def _wrf_next_step_guidance(stage: str, *, status: str, mode: str = "") -> dict:
    """根据 WRF 当前阶段返回下一步 Skill 与动作提示。"""
    normalized_stage = (stage or "unknown").lower()
    if status == "succeeded":
        if mode == "wps_only" or normalized_stage in {"wps", "geogrid", "ungrib", "metgrid"}:
            return {
                "completion_level": "intermediate",
                "counts_as_user_success": False,
                "recommended_next_skill": "wrf-namelist-generation",
                "recommended_next_action": (
                    "WPS 只是中间产物。除非用户明确只要求 WPS，否则必须加载 "
                    "wrf-namelist-generation，依据 met_em_metadata 生成 namelist.input；"
                    "随后再加载 wrf-execution，并用 source_wps_software_run_id 复用本次 WPS。"
                ),
            }
        return {
            "completion_level": "software_run_completed",
            "counts_as_user_success": False,
            "recommended_next_skill": "wrf-output-collection",
            "recommended_next_action": (
                "WRF 软件运行已完成，但还不能直接判定满足用户需求。下一步必须加载 "
                "wrf-output-collection，收集输出并登记 Artifact；随后加载 "
                "wrf-output-validation 对照用户目标验证时间范围、域、分辨率和变量。"
            ),
        }

    if normalized_stage in {"fdda_precheck", "fdda_prepare"}:
        return {
            "completion_level": "blocked",
            "counts_as_user_success": False,
            "recommended_next_skill": "data-preparation",
            "recommended_next_action": (
                "FDDA 输入未满足。下一步加载 data-preparation，按 "
                "simulation-planning/references/radar-fdda-workflow.md 在本地转换雷达数据，"
                "生成 .obs 或 OBS_DOMAIN 后再继续。"
            ),
            "unmet_requirements": ["radar_fdda_input"],
        }
    if normalized_stage == "met_em_gate":
        return {
            "completion_level": "blocked",
            "counts_as_user_success": False,
            "recommended_next_skill": "wrf-namelist-generation",
            "recommended_next_action": (
                "met_em 与当前 namelist 不兼容。下一步加载 wrf-namelist-generation，"
                "依据 met_em_gate 返回的维度、时段或层数错误创建新的 ConfigVersion；"
                "不得继续执行 real.exe，也不得直接改写远程 namelist。"
            ),
            "unmet_requirements": ["met_em_namelist_compatibility"],
        }
    if normalized_stage in {"geogrid", "ungrib", "metgrid", "wps", "wps_upload"}:
        return {
            "completion_level": "blocked",
            "counts_as_user_success": False,
            "recommended_next_skill": "data-preparation",
            "recommended_next_action": (
                "WPS 阶段失败。下一步加载 data-preparation，检查 ERA5、VTable、met_em、"
                "geog_data_path 和远程运行目录，再决定是否重新运行 WPS。"
            ),
            "unmet_requirements": ["wps_inputs"],
        }
    if normalized_stage in {"real", "wrf", "run_wrf", "unknown"}:
        return {
            "completion_level": "failed",
            "counts_as_user_success": False,
            "recommended_next_skill": "recovery-management",
            "recommended_next_action": (
                "WRF 运行阶段失败。下一步加载 recovery-management，读取 rsl、namelist、"
                "met_em 与远程运行目录诊断原因；不要绕开标准工具直接宣称完成。"
            ),
        }
    return {
        "completion_level": "failed",
        "counts_as_user_success": False,
        "recommended_next_skill": "recovery-management",
        "recommended_next_action": (
            "当前 WRF 阶段未成功。下一步加载 recovery-management，基于日志和产物继续排查。"
        ),
    }


def _is_wrf_failure_retryable(stage: str, message: str) -> bool:
    """判断同一输入是否值得原样重试。"""
    normalized_stage = (stage or "").lower()
    lowered_message = (message or "").lower()
    non_retryable_stages = {
        "run_identity",
        "input_binding",
        "source_wps",
        "fdda_precheck",
        "fdda_prepare",
        "met_em_gate",
        "wps_upload",
    }
    if normalized_stage in non_retryable_stages:
        return False
    non_retryable_markers = (
        "num_metgrid_levels",
        "namelist",
        "missing local namelist",
        "source wps workspace does not exist",
        "failed to download",
        "permission denied",
        "no radar .obs",
        "obs_domain",
    )
    return not any(marker in lowered_message for marker in non_retryable_markers)


def _wrf_repeated_failure_guard(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    *,
    mode: str,
) -> dict | None:
    """Stop blind WRF reruns after repeated failures in the same workflow step."""
    if mode != "real":
        return None
    runs = [
        run
        for run in list_software_runs(project_id, conversation_id, simulation_case_id)
        if run.software_name == "WRF"
        and run.workflow_step_id == workflow_step_id
        and str(run.metadata.get("mode") or "real") == "real"
    ]
    runs.sort(key=lambda item: item.created_at or item.started_at or item.software_run_id)

    consecutive_failed: list[dict] = []
    for run in reversed(runs):
        if run.lifecycle_status != "failed":
            break
        consecutive_failed.append({
            "software_run_id": run.software_run_id,
            "stage": run.metadata.get("stage") or run.metadata.get("failure_stage"),
            "failure_reason": run.metadata.get("failure_reason"),
            "config_version_ids": run.config_version_ids,
            "completed_at": run.completed_at,
        })
        if len(consecutive_failed) >= _MAX_CONSECUTIVE_REAL_FAILURES:
            break

    if len(consecutive_failed) < _MAX_CONSECUTIVE_REAL_FAILURES:
        return None

    payload = {
        "status": "rejected",
        "affects_workflow": True,
        "stage": "repeat_failure_guard",
        "error": (
            "同一 WorkflowStep 下 WRF real 模式已连续失败 "
            f"{len(consecutive_failed)} 次。为避免盲目试错，已拒绝继续执行 run_wrf。"
        ),
        "retryable": False,
        "failed_runs": consecutive_failed,
        "required_before_next_run": [
            "读取最近失败 SoftwareRun 的 rsl.error.0000 / rsl.out.0000。",
            "使用 diagnose_rsl_log、search_knowledge 或 web_search 获取证据。",
            "如需修改 namelist，必须说明参数来源、适用版本和必要性。",
            "无法给出证据时，应向用户报告阻塞原因，而不是继续改参数重跑。",
        ],
    }
    payload.update(_wrf_next_step_guidance("run_wrf", status="failed", mode=mode))
    return payload


def _block_wrf_workflow_on_failure(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    *,
    stage: str,
    error: str,
) -> None:
    """将当前 WRF 执行步骤及所属案例同步为 blocked，等待恢复流程处理。"""
    step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )
    if step is None or step.lifecycle_status in {"completed", "skipped", "failed"}:
        return

    reason = f"WRF {stage} 阶段失败：{error}".strip()
    update_workflow_step_status(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        "blocked",
        status_reason=reason[:1000],
    )
    info(
        "[LIFECYCLE] entity=WorkflowStep "
        f"id={workflow_step_id} action=blocked stage={stage} "
        f"simulation_case_id={simulation_case_id}"
    )


def _complete_wrf_execution_workflow(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
) -> None:
    """WRF 同步运行成功后闭合执行步骤，并跳过重复的独立监控步骤。"""
    execution_step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )
    if execution_step is not None:
        if execution_step.lifecycle_status in {"pending", "blocked"}:
            update_workflow_step_status(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                "running",
                status_reason="WRF 同步运行已经开始。",
            )
            execution_step = WorkflowStepManager.get_workflow_step(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
            )
        if execution_step is not None and execution_step.lifecycle_status == "running":
            update_workflow_step_status(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                "completed",
                status_reason="WRF 软件运行成功，SoftwareRun 已完成。",
            )

    for step in list_workflow_steps(project_id, conversation_id, simulation_case_id):
        if step.title != "wrf-job-monitoring":
            continue
        if step.lifecycle_status == "running":
            target_status = "completed"
            reason = "WRF 同步运行期间已经完成状态监控。"
        elif step.lifecycle_status in {"pending", "blocked"}:
            target_status = "skipped"
            reason = "run_wrf 已同步等待运行结束，无需重复执行独立监控步骤。"
        else:
            break
        update_workflow_step_status(
            project_id,
            conversation_id,
            simulation_case_id,
            step.workflow_step_id,
            target_status,
            status_reason=reason,
        )
        break

# ── 工具 1. 执行 WRF 模拟 ─────────────────────────────────────────────

WRF_RUN_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "workflow_step_id": {"type": "string", "description": "WorkflowStep ID"},
        "software_run_id": {"type": "string", "description": "SoftwareRun ID，可选，留空自动创建"},
        "mode": {
            "type": "string",
            "enum": ["real", "wps_only", "reuse", "mock"],
            "description": "执行模式：real 跑完整 WPS+WRF；wps_only 只跑 WPS；reuse 复用远程已有输出；mock 测试",
        },
        "source_wps_software_run_id": {
            "type": "string",
            "description": "real 模式可选。填写前一次 wps_only 运行的 SoftwareRun ID，以复用其 met_em 工作目录。",
        },
        "input_artifact_ids": {
            "type": "array",
            "items": {"type": "string"},
            "description": "本次运行实际使用的 ERA5、雷达观测等输入 Artifact ID",
        },
    },
    "required": ["project_id", "conversation_id", "simulation_case_id", "workflow_step_id"],
}


@tool(name="run_wrf", show_result=True)
@log_tool("运行 WRF 模拟")
def _handle_run_wrf(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    software_run_id: str = "",
    mode: str = "real",
    source_wps_software_run_id: str = "",
    input_artifact_ids: list[str] | None = None,
) -> str:
    """使用 active 的 WPS/WRF ConfigVersion 执行远程模拟并维护 SoftwareRun。

    `input_artifact_ids` 应列出本次真实使用的数据产物；FDDA 场景必须包含雷达
    `.obs` Artifact。配置目录由生命周期记录自动生成，不接受任意目录替代。
    """
    # info("[tool calling]: run_wrf")
    resolved_config_dir = ""
    try:
        guard_payload = _wrf_repeated_failure_guard(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            mode=mode,
        )
    except Exception as exc:
        return json.dumps(
            {
                "status": "failed",
                "affects_workflow": True,
                "error": str(exc),
            },
            ensure_ascii=False,
        )
    if guard_payload is not None:
        return json.dumps(guard_payload, ensure_ascii=False)

    try:
        software_run = ensure_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            "WRF",
            software_run_id=software_run_id,
            description="WRF 中尺度模式软件运行。",
            metadata={"mode": mode},
        )
        trial_index = internal_run_index(software_run)
        required_config_types = (
            ["wps_namelist"]
            if mode == "wps_only"
            else ["wps_namelist", "wrf_namelist"]
        )
        software_run, resolved_config_dir = bind_software_run_inputs(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            required_config_types=required_config_types,
            input_artifact_ids=input_artifact_ids,
        )
        auto_radar_artifact_ids = software_run.metadata.get(
            "auto_bound_radar_artifact_ids",
            [],
        )
        if auto_radar_artifact_ids:
            info(
                "[ARTIFACT] action=auto_bound type=radar_obs "
                f"software_run_id={software_run.software_run_id} "
                f"artifact_ids={json.dumps(auto_radar_artifact_ids, ensure_ascii=False)}"
            )
    except Exception as exc:
        if "software_run" in locals():
            update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                lifecycle_status="failed",
                metadata={"failure_stage": "input_binding", "failure_reason": str(exc)},
            )
        _block_wrf_workflow_on_failure(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            stage="input_binding",
            error=str(exc),
        )
        return json.dumps(
            {
                "status": "failed",
                "affects_workflow": True,
                "error": str(exc),
            },
            ensure_ascii=False,
        )

    def _return_failed_before_provider(stage: str, error: str, details: object | None = None) -> str:
        """在进入 provider 之前失败时，同步把 SoftwareRun 标记为 failed。"""
        updated = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            lifecycle_status="failed",
            metadata={
                "mode": mode,
                "internal_run_index": trial_index,
                "config_dir": resolved_config_dir,
                "failure_stage": stage,
                "failure_reason": error,
                "retryable": False,
            },
        ) or software_run
        _block_wrf_workflow_on_failure(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            stage=stage,
            error=error,
        )
        payload = {
            "status": "failed",
            "affects_workflow": True,
            "stage": stage,
            "error": error,
            "retryable": False,
            "software_run_id": software_run.software_run_id,
            "software_run": updated.to_dict(),
            "internal_run_index": trial_index,
            "config_dir_used": resolved_config_dir,
        }
        payload.update(_wrf_next_step_guidance(stage, status="failed", mode=mode))
        if details is not None:
            payload["details"] = details
        return json.dumps(payload, ensure_ascii=False)

    if source_wps_software_run_id:
        source_run = get_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            source_wps_software_run_id,
        )
        if source_run is None:
            return _return_failed_before_provider(
                "source_wps",
                f"source_wps_software_run_id 不存在: {source_wps_software_run_id}",
            )
        source_stage = str(source_run.metadata.get("stage", ""))
        if source_run.software_name != "WRF" or source_stage != "wps":
            return _return_failed_before_provider(
                "source_wps",
                (
                    "source_wps_software_run_id 必须指向已完成的 WPS-only WRF "
                    f"SoftwareRun，当前 stage={source_stage or 'unknown'}。"
                ),
            )
        if source_run.lifecycle_status != "completed":
            return _return_failed_before_provider(
                "source_wps",
                (
                    "source_wps_software_run_id 对应的 WPS-only SoftwareRun "
                    f"尚未完成，当前状态为 {source_run.lifecycle_status}。"
                ),
            )

    from app.functions.provider_wrf import provider_wrf

    # ── FDDA 预检查：如果 namelist 启用了观测 nudging，确认 OBS_DOMAIN 存在 ──
    if resolved_config_dir:
        nl_path = Path(resolved_config_dir) / "namelist.input"
        if nl_path.exists():
            nl_text = nl_path.read_text(encoding="utf-8")
            active_domains = _active_obs_domains(nl_text)
            if active_domains:
                config_path = Path(resolved_config_dir)
                pending_obs = list(config_path.rglob("*.obs"))
                from app.data_sources.handlers.radar.obs_domain import validate_obs_domain
                for domain in active_domains:
                    obs_file = config_path / f"OBS_DOMAIN{domain}01"
                    if obs_file.exists():
                        validation = validate_obs_domain(obs_file)
                        if not validation["valid"]:
                            return _return_failed_before_provider(
                                "fdda_precheck",
                                f"FDDA 预检查失败: {obs_file.name} 格式无效",
                                validation["errors"],
                            )
                    elif pending_obs:
                        _detail(
                            f"FDDA d{domain:02d}: 检测到雷达 .obs，WPS 完成后将使用 met_em 自动生成 OBS_DOMAIN"
                        )
                    else:
                        return _return_failed_before_provider(
                            "fdda_precheck",
                            (
                                f"FDDA 预检查失败: 缺少 OBS_DOMAIN{domain}01，"
                                "且 config_dir 下没有可转换的雷达 .obs 文件"
                            ),
                        )

    update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run.software_run_id,
        lifecycle_status="running",
        metadata={
            "mode": mode,
            "internal_run_index": trial_index,
            "config_dir": resolved_config_dir,
        },
    )

    simulation_case = SimulationCaseManager.get_simulation_case(
        project_id,
        conversation_id,
        simulation_case_id,
    )
    domain_requirement = (
        (simulation_case.metadata or {}).get("domain_requirement")
        if simulation_case is not None
        else None
    )
    result = provider_wrf(
        case_id=simulation_case_id,
        mode=mode,
        config_dir=resolved_config_dir,
        software_run_id=software_run.software_run_id,
        source_wps_software_run_id=source_wps_software_run_id,
        domain_requirement=domain_requirement,
    )

    if result.status == "succeeded":
        data = result.data
        domains = data.get("wrf", {}).get("wrfout_domains", [])
        wrfout_files = data.get("wrf", {}).get("wrfout_files", [])
        phases = data.get("phases", {})
        diagnostics = data.get("diagnostics", {})
        stage = data.get("stage") or diagnostics.get("stage") or ("wps" if mode == "wps_only" else "wrf")

        def _normalize_phase_status(phase: dict) -> str:
            """把 provider 内部状态统一成前端和 LLM 都容易理解的状态。"""
            raw_status = str(phase.get("status") or "").lower()
            if raw_status in {"succeeded", "completed", "ok", "done", "pass", "passed"}:
                return "ok"
            if raw_status in {"failed", "error", "crashed", "rejected"}:
                return "failed"
            if "ec" in phase:
                return "ok" if phase.get("ec") == 0 else "failed"
            return raw_status or "done"

        failed_phases = [
            phase_name
            for phase_name, phase_payload in phases.items()
            if isinstance(phase_payload, dict)
            and _normalize_phase_status(phase_payload) == "failed"
        ]
        if failed_phases:
            failure_reason = (
                "provider 返回 succeeded，但以下执行阶段失败："
                + ", ".join(failed_phases)
            )
            updated_run = update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                lifecycle_status="failed",
                metadata={
                    "mode": mode,
                    "stage": stage,
                    "source_wps_software_run_id": source_wps_software_run_id,
                    "internal_run_index": trial_index,
                    "config_dir": resolved_config_dir,
                    "remote_dirs": diagnostics.get("remote_dirs", {}),
                    "log_paths": diagnostics.get("log_paths", {}),
                    "failure_reason": failure_reason,
                    "failed_phases": failed_phases,
                    "provider_status_mismatch": True,
                },
            ) or software_run
            _block_wrf_workflow_on_failure(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                stage=failed_phases[0],
                error=failure_reason,
            )
            failed_payload = {
                "status": "failed",
                "affects_workflow": True,
                "stage": failed_phases[0],
                "mode": mode,
                "software_run_id": software_run.software_run_id,
                "software_run": updated_run.to_dict(),
                "internal_run_index": trial_index,
                "error": failure_reason,
                "retryable": False,
                "phases": phases,
                "phase_status": {
                    k: _normalize_phase_status(v)
                    for k, v in phases.items()
                    if isinstance(v, dict)
                },
                "config_dir_used": resolved_config_dir,
                "remote_dirs": diagnostics.get("remote_dirs", {}),
                "log_paths": diagnostics.get("log_paths", {}),
            }
            failed_payload.update(
                _wrf_next_step_guidance(failed_phases[0], status="failed", mode=mode)
            )
            return json.dumps(failed_payload, ensure_ascii=False)

        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            lifecycle_status="completed",
            metadata={
                "mode": mode,
                "stage": stage,
                "source_wps_software_run_id": source_wps_software_run_id,
                "internal_run_index": trial_index,
                "config_dir": resolved_config_dir,
                "wrfout_count": len(wrfout_files),
                "met_em_count": data.get("wps", {}).get("met_em_count", 0),
                "met_em_metadata": data.get("wps", {}).get("met_em_metadata", {}),
                "remote_run_dir": data.get("wrf", {}).get("remote_run_dir", ""),
                "remote_dirs": diagnostics.get("remote_dirs", {}),
                "log_paths": diagnostics.get("log_paths", {}),
                "fdda_verification": phases.get("fdda_verify", {}),
            },
        ) or software_run
        remote_run_dir = (
            data.get("wrf", {}).get("remote_run_dir", "")
            or diagnostics.get("remote_dirs", {}).get("remote_run_dir", "")
        )
        if remote_run_dir:
            register_software_run_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                ref_type="remote_run_directory",
                provider="ssh",
                external_id=software_run.software_run_id,
                uri=remote_run_dir,
                description="WRF/WPS 本次远程运行目录。",
            )
            register_software_run_output_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                workflow_step_id=workflow_step_id,
                name=f"WRF remote output for {software_run.software_run_id}",
                description="WRF/WPS 运行完成后尚未收集到本地的远程输出。",
                artifact_type="wrf_output",
                remote_path=remote_run_dir,
                metadata={"stage": stage, "wrfout_count": len(wrfout_files)},
            )
        log_paths = [
            value
            for value in diagnostics.get("log_paths", {}).values()
            if isinstance(value, str) and value
        ]
        register_software_run_log_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            workflow_step_id=workflow_step_id,
            software_name="WRF",
            remote_paths=log_paths,
        )
        updated_run = get_software_run(
            project_id, conversation_id, simulation_case_id, software_run.software_run_id
        ) or updated_run
        if mode != "wps_only":
            _complete_wrf_execution_workflow(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
            )
        success_payload = {
            "status": "succeeded",
            "stage": stage,
            "mode": mode,
            "software_run_id": software_run.software_run_id,
            "software_run": updated_run.to_dict(),
            "internal_run_index": trial_index,
            "domains": domains,
            "met_em_count": data.get("wps", {}).get("met_em_count", 0),
            "met_em_metadata": data.get("wps", {}).get("met_em_metadata", {}),
            "wrfout_count": len(wrfout_files),
            "wrfout_files": wrfout_files,
            "remote_run_dir": remote_run_dir,
            "phase_status": {
                k: _normalize_phase_status(v)
                for k, v in phases.items()
            },
            "fdda_verification": phases.get("fdda_verify", {}),
            "config_dir_used": resolved_config_dir,
            "remote_dirs": diagnostics.get("remote_dirs", {}),
            "log_paths": diagnostics.get("log_paths", {}),
            "stdout_tail": diagnostics.get("stdout_tail", {}),
            "stderr_tail": diagnostics.get("stderr_tail", {}),
            "message": result.message,
        }
        success_payload.update(_wrf_next_step_guidance(stage, status="succeeded", mode=mode))
        _result_json = json.dumps(success_payload, ensure_ascii=False)
        return _result_json
    else:
        phases = result.data.get("phases", {}) if result.data else {}
        diagnostics = result.data.get("diagnostics", result.data) if result.data else {}
        stage = diagnostics.get("stage") or "unknown"
        retryable = _is_wrf_failure_retryable(stage, result.message)
        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            lifecycle_status="failed",
            metadata={
                "mode": mode,
                "stage": stage,
                "source_wps_software_run_id": source_wps_software_run_id,
                "internal_run_index": trial_index,
                "config_dir": resolved_config_dir,
                "remote_dirs": diagnostics.get("remote_dirs", {}),
                "log_paths": diagnostics.get("log_paths", {}),
                "stdout_tail": diagnostics.get("stdout_tail", {}),
                "stderr_tail": diagnostics.get("stderr_tail", {}),
                "failure_reason": result.message,
                "retryable": retryable,
            },
        ) or software_run
        _block_wrf_workflow_on_failure(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            stage=stage,
            error=result.message,
        )
        remote_run_dir = diagnostics.get("remote_dirs", {}).get("remote_run_dir", "")
        if remote_run_dir:
            register_software_run_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                ref_type="remote_run_directory",
                provider="ssh",
                external_id=software_run.software_run_id,
                uri=remote_run_dir,
                description="失败的 WRF/WPS 远程运行目录，供恢复流程诊断。",
            )
        log_paths = [
            value
            for value in diagnostics.get("log_paths", {}).values()
            if isinstance(value, str) and value
        ]
        register_software_run_log_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            workflow_step_id=workflow_step_id,
            software_name="WRF",
            remote_paths=log_paths,
        )
        updated_run = get_software_run(
            project_id, conversation_id, simulation_case_id, software_run.software_run_id
        ) or updated_run
        failed_payload = {
            "status": "failed",
            "affects_workflow": True,
            "stage": stage,
            "mode": mode,
            "software_run_id": software_run.software_run_id,
            "software_run": updated_run.to_dict(),
            "internal_run_index": trial_index,
            "error": result.message,
            "retryable": retryable,
            "phases": phases,
            "config_dir_used": resolved_config_dir,
            "remote_dirs": diagnostics.get("remote_dirs", {}),
            "log_paths": diagnostics.get("log_paths", {}),
            "stdout_tail": diagnostics.get("stdout_tail", {}),
            "stderr_tail": diagnostics.get("stderr_tail", {}),
        }
        failed_payload.update(_wrf_next_step_guidance(stage, status="failed", mode=mode))
        return json.dumps(failed_payload, ensure_ascii=False)


# ── 工具 2. 提取指标 ───────────────────────────────────────────────────

EXTRACT_METRICS_SCHEMA = {
    "type": "object",
    "properties": {
        "trial_dir": {
            "type": "string",
            "description": "trial 目录路径（包含 wrfout 文件）",
        },
        "domains": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "要检查的域编号列表",
        },
    },
    "required": ["trial_dir"],
}


@tool(name="extract_metrics", show_result=True)
@log_tool("提取指标")
def _handle_extract_metrics(trial_dir: str, domains: list[int] | None = None) -> str:
    """读取本地 trial 目录下的 wrfout 文件，提取所有域的温度、风速、压力等指标。"""
    # info("[tool calling]: extract_metrics")

    from app.functions.extract_metrics import extract_wrf_metrics

    result = extract_wrf_metrics(trial_dir=trial_dir, domains=domains)
    return json.dumps(result, ensure_ascii=False, default=str, indent=2)


# ── 工具 3. 护栏检查 ──────────────────────────────────────────────────

GUARD_CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "metrics_json": {
            "type": "string",
            "description": "extract_metrics 输出的完整 JSON 字符串（stage=wrf 时必填）",
        },
        "stage": {
            "type": "string",
            "enum": ["wrf", "palm"],
            "description": "模拟类型：wrf（默认）或 palm",
        },
        "trial_dir": {
            "type": "string",
            "description": "trial 目录路径（stage=palm 时必填，直接扫描 PALM 输出文件）",
        },
    },
    "required": [],
}


@tool(name="check_guard", show_result=True)
@log_tool("护栏检查")
def _handle_guard_check(
    metrics_json: str = "",
    stage: str = "wrf",
    trial_dir: str = "",
) -> str:
    """安全护栏检查。检查 NaN、CFL 不稳定性、物理范围越界等硬约束。

    WRF 模式：传入 metrics_json（来自 extract_metrics）
    PALM 模式：直接传入 trial_dir，扫描 PALM 输出文件
    """
    # info("[tool calling]: check_guard")

    if stage == "palm":
        if not trial_dir:
            return json.dumps({
                "status": "error",
                "error": "PALM 模式需要提供 trial_dir",
            }, ensure_ascii=False)
        from app.functions.guard_check import check_guard_palm
        result = check_guard_palm(trial_dir)
        return json.dumps(result, ensure_ascii=False, indent=2)

    # WRF 模式（默认）
    if not metrics_json:
        return json.dumps({
            "status": "error",
            "error": "WRF 模式需要提供 metrics_json",
        }, ensure_ascii=False)
    from app.functions.guard_check import check_guard

    metrics = json.loads(metrics_json)
    namelist = metrics.get("namelist_summary", {})
    result = check_guard(metrics=metrics, namelist=namelist)
    return json.dumps(result, ensure_ascii=False, indent=2)


# ── 工具 4. 需求契约检查 ──────────────────────────────────────────────

REQUIREMENT_CHECK_SCHEMA = {
    "type": "object",
    "properties": {
        "metrics_json": {
            "type": "string",
            "description": "extract_metrics 输出的完整 JSON 字符串（stage=wrf 时必填）",
        },
        "domains_required": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "需求中要求的域编号，如 [1,2,3,4]",
        },
        "t2_min": {
            "type": "number",
            "description": "期望 T2 最小值 (K)",
        },
        "t2_max": {
            "type": "number",
            "description": "期望 T2 最大值 (K)",
        },
        "stage": {
            "type": "string",
            "enum": ["wrf", "palm"],
            "description": "模拟类型：wrf（默认）或 palm",
        },
        "trial_dir": {
            "type": "string",
            "description": "trial 目录路径（stage=palm 时必填，直接检查 PALM 输出）",
        },
        "output_dt_sec": {
            "type": "integer",
            "description": "期望 PALM 输出时间间隔秒数（stage=palm 时可选）",
        },
        "required_vars": {
            "type": "array",
            "items": {"type": "string"},
            "description": "期望 PALM 输出中包含的变量列表（stage=palm 时可选）",
        },
    },
    "required": [],
}


@tool(name="check_requirement", show_result=True)
@log_tool("需求检查")
def _handle_requirement_check(
    metrics_json: str = "",
    domains_required: list[int] | None = None,
    t2_min: float | None = None,
    t2_max: float | None = None,
    stage: str = "wrf",
    trial_dir: str = "",
    output_dt_sec: int | None = None,
    required_vars: list[str] | None = None,
) -> str:
    """对照需求契约检查结果。

    WRF 模式：传入 metrics_json + domains_required + t2_min/t2_max
    PALM 模式：传入 trial_dir + 可选 output_dt_sec + required_vars
    """
    # info("[tool calling]: check_requirement")
    if stage == "palm":
        if not trial_dir:
            return json.dumps({
                "status": "error",
                "error": "PALM 模式需要提供 trial_dir",
            }, ensure_ascii=False)
        from pathlib import Path
        from app.functions.requirement import PalmRequirement

        palm_out_dir = str(Path(trial_dir) / "palm_output")
        req = PalmRequirement(
            output_dt_sec=output_dt_sec,
            required_vars=required_vars,
        )
        result = req.check(palm_out_dir)
        result["status"] = "succeeded" if result["passed"] else "failed"
        return json.dumps(result, ensure_ascii=False, indent=2)

    # WRF 模式（默认）
    if not metrics_json or domains_required is None:
        return json.dumps({
            "status": "error",
            "error": "WRF 模式需要提供 metrics_json 和 domains_required",
        }, ensure_ascii=False)
    from app.functions.requirement import WrfRequirement

    metrics = json.loads(metrics_json)
    t2_range = (t2_min, t2_max) if t2_min is not None and t2_max is not None else None

    req = WrfRequirement(
        domains_required=domains_required,
        t2_range_k=t2_range,
    )
    result = req.check_metrics(metrics)
    return json.dumps(result, ensure_ascii=False, indent=2)


# ── 工具 5. 生成绘图建议 ──────────────────────────────────────────────

GENERATE_PLOTS_SCHEMA = {
    "type": "object",
    "properties": {
        "trial_dir": {
            "type": "string",
            "description": "trial 目录路径（含 wrfout 文件）",
        },
        "output_dir": {
            "type": "string",
            "description": "输出目录（可选，AI 决定最终输出路径）",
        },
        "mode": {
            "type": "string",
            "enum": ["recommend", "interactive", "catalog"],
            "description": "模式：recommend=推荐3张，interactive=按分类筛选，catalog=列出全部可绘图",
        },
        "category": {
            "type": "string",
            "description": "分类筛选（mode=interactive 时用）。可选：地形与网格设置图 / 空间水平分布图 / 垂直剖面与层结曲线图 / 时间序列与演变图 / 模型评估与统计诊断图 / 能量与通量图 / 降水与云微物理图",
        },
        "domain": {
            "type": "integer",
            "description": "域编号（可选，默认自动检测所有域）",
        },
    },
    "required": ["trial_dir"],
}


@tool(name="generate_plots", show_result=True)
@log_tool("生成绘图建议")
def _handle_generate_plots(
    trial_dir: str,
    output_dir: str = "",
    mode: str = "recommend",
    category: str = "",
    domain: int = 0,
) -> str:
    """扫描 wrfout 文件，生成结构化的绘图建议（含自然语言提示词）。

    AI 收到建议后用 execute_python 自行编写代码完成绘图。
    三种模式：
      - recommend（默认）：推荐 3 张最常用的图（风场/温度/时序）
      - interactive：查看指定分类下的可绘图列表
      - catalog：列出当前数据所有可绘图
    """
    # info("[tool calling]: generate_plots")
    from pathlib import Path
    import re
    from app.common.artifact import _filesystem_path
    td = Path(trial_dir)
    fs_td = _filesystem_path(td)
    wrfout_files = sorted(fs_td.glob("wrfout_d0*"))

    # ── 扫描 wrfout 文件 ───────────────────────────────────────────
    domains_map: dict[int, list[Path]] = {}
    pattern = re.compile(r"wrfout_d0(\d+)_(\d{4}-\d{2}-\d{2}_\d{2}:\d{2}:\d{2})")
    for f in wrfout_files:
        m = pattern.search(f.name)
        if m:
            d = int(m.group(1))
            domains_map.setdefault(d, []).append(f)

    if not wrfout_files:
        return json.dumps({"status": "failed", "error": "当前 trial 目录下未找到 wrfout 文件"}, ensure_ascii=False)

    # ── 探测变量 ────────────────────────────────────────────────────
    detected_vars: set[str] = set()
    has_3d = False
    n_times_per_domain: dict[str, int] = {}
    for d, files in domains_map.items():
        n_times_per_domain[f"d{d:02d}"] = len(files)
        try:
            import xarray as xr
            ds = xr.open_dataset(str(files[0]), engine="netcdf4")
            detected_vars.update(set(ds.data_vars.keys()))
            has_3d = has_3d or any(v in ds.data_vars for v in ["U", "V", "T", "QVAPOR", "PH", "PHB"])
            nxy = [ds.dims.get("west_east", 0), ds.dims.get("south_north", 0)]
            ds.close()
        except Exception:
            pass

    multi_time = any(v > 1 for v in n_times_per_domain.values())

    # ── ERA5 / PALM / sibling trial 检测 ──────────────────────────
    era5_dir = fs_td.parent / "era5"
    era5_available = era5_dir.exists() and any(era5_dir.glob("*.nc"))

    sibling_trials = sorted(fs_td.parent.glob("trial_*"))
    other_trials = [s.name for s in sibling_trials if s.resolve() != fs_td.resolve()]
    has_sibling_trials = bool(other_trials)

    palm_out = fs_td / "palm_output"
    palm_available = palm_out.exists() and any(palm_out.glob("*.nc"))

    palm_input = fs_td / "palm_input"
    palm_input_available = palm_input.exists() and any(palm_input.glob("*.nc"))

    # ── 导入提示词库 ────────────────────────────────────────────────
    from agent.tools.wrf.plot_prompts import (
        get_available_plots,
        get_recommendations,
        get_categories_with_counts,
        get_prompt,
        PLOT_INDEX,
        CATEGORY_ORDER,
        get_plot_ids_by_category,
    )

    # ── 按 mode 返回 ────────────────────────────────────────────────
    avail = get_available_plots(
        detected_vars, has_3d, multi_time,
        has_sibling_trials, era5_available, palm_available or palm_input_available,
    )
    avail_ids = {p["id"] for p in avail}

    result: dict = {
        "status": "succeeded",
        "mode": mode,
        "wrfout_summary": {
            "total_files": len(wrfout_files),
            "domains": sorted(domains_map.keys()),
            "n_times_per_domain": n_times_per_domain,
            "detected_vars": sorted(detected_vars),
            "has_3d": has_3d,
        },
        "era5_available": era5_available,
        "sibling_trials": other_trials,
        "output_dir": output_dir or str(td / "plots"),
    }

    if mode == "recommend":
        recs = get_recommendations(
            detected_vars, has_3d, multi_time,
            has_sibling_trials, era5_available, palm_available or palm_input_available,
        )
        result["recommendations"] = [
            {"id": p["id"], "name": p["name"], "cat": p["cat"]}
            for p in recs
        ]
        # 附带前 3 张推荐图的完整提示词
        result["prompts"] = {
            p["id"]: get_prompt(p["id"])
            for p in recs
        }

    elif mode == "interactive":
        if category:
            # 返回该分类下的图列表+提示词
            cat_ids = [pid for pid in get_plot_ids_by_category(category) if pid in avail_ids]
            result["category"] = category
            result["plots"] = [
                {"id": pid, "name": PLOT_INDEX[pid]["name"]}
                for pid in cat_ids
            ]
            # 附带每张图的提示词
            result["prompts"] = {
                pid: get_prompt(pid)
                for pid in cat_ids
            }
        else:
            # 未指定分类，返回各分类 + 可用数量
            result["categories"] = get_categories_with_counts(
                detected_vars, has_3d, multi_time,
                has_sibling_trials, era5_available, palm_available or palm_input_available,
            )

    elif mode == "catalog":
        # 按分类组织
        cats = get_categories_with_counts(
            detected_vars, has_3d, multi_time,
            has_sibling_trials, era5_available, palm_available or palm_input_available,
        )
        result["catalog"] = []
        for c in cats:
            cat_id = c["cat"]
            cat_plots = [
                {"id": p["id"], "name": p["name"]}
                for p in avail if p["cat"] == cat_id
            ]
            result["catalog"].append({
                "category": cat_id,
                "count": c["count"],
                "plots": cat_plots,
            })
        # 附带所有可用图的提示词
        result["prompts"] = {
            p["id"]: get_prompt(p["id"])
            for p in avail
        }

    return json.dumps(result, ensure_ascii=False)


# ── 工具 6. 应用参数修改 ───────────────────────────────────────────────

APPLY_CHANGES_SCHEMA = {
    "type": "object",
    "properties": {
        "current_params_json": {
            "type": "string",
            "description": "当前 wrf_params 的 JSON",
        },
        "changes_json": {
            "type": "string",
            "description": "要应用的修改列表 JSON。格式: [{\"parameter\": \"mp_physics\", \"new_value\": 8, \"confidence\": \"high\", \"rationale\": \"为什么改这个参数\"}]。普通参数可直接应用；domain 结构参数会返回 requires_regeneration；用户约束和环境绑定参数会被拒绝直接修改。rationale 为可选字段。",
        },
    },
    "required": ["current_params_json", "changes_json"],
}


@tool(name="apply_changes", show_result=True)
@log_tool("应用参数修改")
def _handle_apply_changes(current_params_json: str, changes_json: str) -> str:
    """验证参数修改，并区分直接应用、拒绝和完整配置重生成。"""
    # info("[tool calling]: apply_changes")

    from app.functions.apply_decision import (
        validate_decision,
        apply_namelist_changes,
    )

    current_params = json.loads(current_params_json)
    changes = json.loads(changes_json)

    # 规范格式：AI 可能传 {"param": val} 或 [{"parameter": "param", "value": val}]
    if isinstance(changes, dict):
        changes = [{"parameter": k, "new_value": v} for k, v in changes.items()]

    # 构建决策 dict
    decision = {
        "assessment": "needs_improvement",
        "changes": changes,
    }

    # 先分类，避免结构参数被零散覆盖或混合修改被部分应用。
    validation = validate_decision(decision, current_params)
    if validation["status"] == "rejected":
        return json.dumps({
            "status": "rejected",
            "changes": changes,
            "affected_parameters": validation["protected_parameters"],
            "errors": validation["errors"],
            "warnings": validation["warnings"],
        }, ensure_ascii=False)

    if validation["status"] == "requires_regeneration":
        return json.dumps({
            "status": "requires_regeneration",
            "changes": changes,
            "affected_parameters": validation["regeneration_parameters"],
            "reason": (
                "Domain structure parameters must be regenerated as a coherent "
                "WPS/WRF configuration; no parameter was applied in place."
            ),
            "next_action": {
                "skill": "wrf-namelist-generation",
                "create_new_config_version": True,
                "validate_before_execution": True,
            },
            "warnings": validation["warnings"],
        }, ensure_ascii=False)

    # 应用
    new_params = apply_namelist_changes(current_params, changes)
    return json.dumps({
        "status": "applied",
        "changes": changes,
        "affected_parameters": [
            change.get("parameter", "") for change in changes
        ],
        "new_params": new_params,
        "warnings": validation["warnings"],
    }, ensure_ascii=False, default=str, indent=2)


# ── 经验文件补全 ────────────────────────────────────────────────────


def _fill_from_published_skills(params: dict, provenance) -> list[dict]:
    """只从通过评测并发布的 Skill 中补全参数。

    原始 Markdown 经验仍可供模型检索，但不再直接自动修改科学配置。
    """
    from agent.evolution.skill_registry import SkillRegistry

    _context = dict(params)
    _context["stage"] = "wrf"
    _dx = params.get("dx", [])
    if isinstance(_dx, list) and _dx:
        _context["inner_dx_m"] = _dx[-1]
    elif isinstance(_dx, (int, float)):
        _context["inner_dx_m"] = _dx
    matches = SkillRegistry().match(_context, limit=3)
    applied = []
    for skill in matches:
        values = {
            key: value
            for key, value in skill.get("recommended_params", {}).items()
            if key in _KNOWN_NAMELIST_KEYS
        }
        filled = provenance.fill_missing(
            params,
            values,
            source_type="skill",
            source_id=f"{skill['id']}@v{skill.get('version', 1)}",
            reason=skill.get("summary", "已发布 Skill 参数建议"),
            evidence=skill.get("evidence", []),
        )
        if filled:
            applied.append({
                "skill_id": skill["id"],
                "version": skill.get("version", 1),
                "match_score": skill.get("match_score", 0),
                "parameters": filled,
            })
    return applied


def _parse_experience_params(content: str) -> dict:
    """从经验文件 Markdown 中提取 WRF 参数。

    支持格式:
    - "dx=[27000,9000,3000,1000]"
    - "dx: 27000, 9000, 3000, 1000"
    - "mp_physics=8 (Thompson)"
    - "- **dx**: [27000, 9000, 3000, 1000]"
    """
    import re
    _params = {}

    # 模式 1: key=[val, val, ...] 或 key=[val val ...]
    _array_pat = re.compile(
        r'(?:-\s*\*{0,2})?(\w[\w_]*)\s*[:=]\s*\[([^\]]+)\]',
        re.IGNORECASE,
    )
    for _m in _array_pat.finditer(content):
        _k, _v_str = _m.groups()
        if _k in _KNOWN_NAMELIST_KEYS:
            _vals = re.findall(r'[-\d.]+', _v_str)
            if len(_vals) > 1:
                _params[_k] = [int(float(v)) if '.' not in v else float(v) for v in _vals]
            elif _vals:
                _params[_k] = int(float(_vals[0])) if '.' not in _vals[0] else float(_vals[0])

    # 模式 2: key=value (单值，不在数组中)
    _single_pat = re.compile(
        r'(?:-\s*\*{0,2})?(\w[\w_]*)\s*[:=]\s*(\d+(?:\.\d+)?)',
        re.IGNORECASE,
    )
    for _m in _single_pat.finditer(content):
        _k, _v = _m.groups()
        if _k in _KNOWN_NAMELIST_KEYS and _k not in _params:
            _params[_k] = int(float(_v)) if '.' not in _v else float(_v)

    return _params


# ── 工具 8. 生成 namelist 配置 ─────────────────────────────────────────

# 检查父配置版本存在且类型一致，避免写入文件后才发现版本链无效。
def _validate_parent_namelist_version(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    parent_config_version_id: str,
    expected_config_type: str,
) -> None:
    if not parent_config_version_id:
        return
    parent = get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        parent_config_version_id,
    )
    if parent is None:
        raise ValueError(f"父 ConfigVersion 不存在: {parent_config_version_id}")
    if parent.config_type != expected_config_type:
        raise ValueError(
            f"父 ConfigVersion {parent_config_version_id} 的类型应为 "
            f"{expected_config_type}，实际为 {parent.config_type}。"
        )


# 规整 LLM 输出的配置文本，只处理换行，不修改任何参数。
def _normalize_namelist_content(content: str, file_name: str) -> str:
    if not isinstance(content, str) or not content.strip():
        raise ValueError(f"{file_name} 内容不能为空。")
    normalized = content.replace("\r\n", "\n").replace("\r", "\n")
    return normalized.rstrip() + "\n"


@tool(name="save_namelist_config", show_result=True)
@log_tool(
    "保存 namelist 配置",
    log_fields=(
        "project_id",
        "conversation_id",
        "simulation_case_id",
        "workflow_step_id",
    ),
)
def _handle_save_namelist_config(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    wps_content: str = "",
    wrf_content: str = "",
    parent_wps_config_version_id: str = "",
    parent_wrf_config_version_id: str = "",
    generation_summary: str = "",
    reference_files: list[str] | None = None,
) -> str:
    """保存 LLM 生成的 namelist.wps 和／或 namelist.input 完整文本。

    本工具只负责持久化和生命周期登记，不计算 domain 参数、
    不补全缺失项、不修复配置，也不代替 wrf-namelist-validation。

    Args:
        project_id: 当前 Project ID。
        conversation_id: 当前 Conversation ID。
        simulation_case_id: 当前 SimulationCase ID。
        workflow_step_id: 当前 namelist 生成 WorkflowStep ID。
        wps_content: 可选的 namelist.wps 完整文本。
        wrf_content: 可选的 namelist.input 完整文本。
        parent_wps_config_version_id: 可选的 WPS 父配置版本 ID。
        parent_wrf_config_version_id: 可选的 WRF 父配置版本 ID。
        generation_summary: LLM 对配置设计依据的简要说明；WPS 配置必须包含
            execute_python 返回的 domain 计算结果和 checks_passed 状态。
        reference_files: 本次实际读取的模板、知识文件路径或官方网页 URL。
    """
    try:
        if not wps_content.strip() and not wrf_content.strip():
            raise ValueError("至少需要提供 namelist.wps 或 namelist.input 的完整文本。")
        normalized_wps = (
            _normalize_namelist_content(wps_content, "namelist.wps")
            if wps_content.strip()
            else ""
        )
        normalized_wrf = (
            _normalize_namelist_content(wrf_content, "namelist.input")
            if wrf_content.strip()
            else ""
        )
        resolved_references = [
            str(path).strip()
            for path in (reference_files or [])
            if str(path).strip()
        ]

        shared_metadata = {
            "generation_method": "llm_full_text",
            "generation_summary": generation_summary.strip(),
            "reference_files": resolved_references,
        }
        result: dict[str, object] = {"status": "succeeded", "files": {}}
        if normalized_wps:
            _validate_parent_namelist_version(
                project_id,
                conversation_id,
                simulation_case_id,
                parent_wps_config_version_id,
                "wps_namelist",
            )
            wps_config_version_id = new_config_version_id()
            wps_path = _default_config_version_dir(
                project_id,
                conversation_id,
                simulation_case_id,
                "wps_namelist",
                wps_config_version_id,
            ) / "namelist.wps"
            wps_path.write_text(normalized_wps, encoding="utf-8")
            artifact_id, version_id = _register_config_artifact_and_version(
                project_id, conversation_id, simulation_case_id, workflow_step_id,
                config_version_id=wps_config_version_id,
                parent_config_version_id=parent_wps_config_version_id or None,
                artifact_id="", name="WPS namelist", config_type="wps_namelist",
                artifact_type="wps_namelist", files=[wps_path],
                source_tool="save_namelist_config", metadata=shared_metadata,
            )
            result.update({"wps_config_version_id": version_id, "wps_artifact_id": artifact_id})
            result["files"]["namelist_wps"] = str(wps_path)
        if normalized_wrf:
            _validate_parent_namelist_version(
                project_id, conversation_id, simulation_case_id,
                parent_wrf_config_version_id, "wrf_namelist",
            )
            wrf_workflow_step_id = workflow_step_id
            if parent_wps_config_version_id:
                parent_wps_config = get_config_version(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    parent_wps_config_version_id,
                )
                if parent_wps_config is not None and parent_wps_config.workflow_step_id:
                    wrf_workflow_step_id = parent_wps_config.workflow_step_id
            wrf_config_version_id = new_config_version_id()
            wrf_path = _default_config_version_dir(
                project_id, conversation_id, simulation_case_id,
                "wrf_namelist", wrf_config_version_id,
            ) / "namelist.input"
            wrf_path.write_text(normalized_wrf, encoding="utf-8")
            artifact_id, version_id = _register_config_artifact_and_version(
                project_id, conversation_id, simulation_case_id, wrf_workflow_step_id,
                config_version_id=wrf_config_version_id,
                parent_config_version_id=parent_wrf_config_version_id or None,
                artifact_id="", name="WRF namelist", config_type="wrf_namelist",
                artifact_type="wrf_namelist", files=[wrf_path],
                source_tool="save_namelist_config", metadata=shared_metadata,
            )
            result.update({"wrf_config_version_id": version_id, "wrf_artifact_id": artifact_id})
            result["files"]["namelist_input"] = str(wrf_path)
            result["wrf_workflow_step_id_used"] = wrf_workflow_step_id
        return json.dumps(result, ensure_ascii=False)
    except Exception as exc:
        return json.dumps(
            {"status": "failed", "error": str(exc)},
            ensure_ascii=False,
        )


# 旧 generate_namelist 实现保留供追溯，不再注册为 LLM 工具。
GENERATE_NAMELIST_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "workflow_step_id": {"type": "string", "description": "WorkflowStep ID"},
        "parent_wps_config_version_id": {
            "type": "string",
            "description": "本次 WPS 配置基于的旧 ConfigVersion ID；留空表示首个版本。",
        },
        "parent_wrf_config_version_id": {
            "type": "string",
            "description": "本次 WRF 配置基于的旧 ConfigVersion ID；留空表示首个版本。",
        },
        "params_json": {
            "type": "string",
            "description": (
                "namelist 参数的 JSON 字符串。支持所有 WRF namelist 参数，"
                "列表参数用数组表示。必填: max_dom, start_year, start_month, "
                "start_day, start_hour, end_year, end_month, end_day, end_hour。"
                "常用: dx, dy, e_we, e_sn, mp_physics, ra_lw_physics, "
                "ra_sw_physics, bl_pbl_physics, sf_sfclay_physics, "
                "sf_surface_physics, cu_physics, e_vert, time_step。"
                "如果传了 scenario，可用 params_json 做增量覆盖。"
                "使用场景预设时，可以传入 center_lat/center_lon 自动计算嵌套位置。"
                "未提供的参数将使用预设或合理默认值。"
            ),
        },
        "scenario": {
            "type": "string",
            "description": "场景预设名称（可选）。预设包含完整的已验证参数（dx, e_we, 物理方案等），params_json 中的同名参数会覆盖预设值。当前支持: chengdu_4nest",
        },
    },
    "required": [
        "project_id",
        "conversation_id",
        "simulation_case_id",
        "workflow_step_id",
        "params_json",
    ],
}


# @tool(name="generate_namelist", show_result=True)
# @log_tool("生成 namelist")
def _handle_generate_namelist(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    params_json: str,
    parent_wps_config_version_id: str = "",
    parent_wrf_config_version_id: str = "",
    scenario: str = "",
) -> str:
    """根据参数生成 namelist.input 和 namelist.wps 配置文件并写入本地目录。

    在调用 run_wrf 之前必须先调用此工具生成配置文件。
    传入 params_json 包含 max_dom, dx, dy, e_we, e_sn 等关键参数。
    可选传入 scenario 加载场景预设（如 chengdu_4nest），params_json 覆盖预设值。"""
    # info("[tool calling]: generate_namelist")
    import json, math
    from pathlib import Path

    # ── 输入验证 ──
    try:
        params = json.loads(params_json)
    except json.JSONDecodeError as e:
        return json.dumps({"status": "failed", "error": f"params_json 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(params, dict):
        return json.dumps({"status": "failed", "error": "params_json 必须是一个 JSON 对象"}, ensure_ascii=False)

    from agent.evolution.provenance import ParameterProvenance
    provenance = ParameterProvenance()
    user_params = dict(params)
    provenance.seed_user(user_params)
    applied_skills = []

    # ── 加载场景预设 ──
    if scenario:
        _scenario_path = _V4_ROOT / "config" / "scenarios" / f"{scenario}.json"
        if not _scenario_path.exists():
            return json.dumps({"status": "failed", "error": f"场景预设不存在: {scenario}"}, ensure_ascii=False)
        try:
            _scenario_data = json.loads(_scenario_path.read_text(encoding="utf-8"))
            _scenario_params = _scenario_data.get("params", {})
            _merged = dict(_scenario_params)
            _merged.update(params)
            params = _merged
            for _key, _value in _scenario_params.items():
                if _key not in user_params:
                    provenance.set(
                        _key,
                        _value,
                        "scenario",
                        source_id=scenario,
                        reason=_scenario_data.get("description", "已验证场景预设"),
                        evidence=[str(_scenario_path)],
                    )
            info(f"已加载场景预设: {scenario}")
        except Exception as e:
            return json.dumps({"status": "failed", "error": f"场景预设加载失败: {e}"}, ensure_ascii=False)

    # ── 从已发布 Skill 自动补全。候选经验和原始 Markdown 不直接生效。──
    applied_skills = _fill_from_published_skills(params, provenance)
    if applied_skills:
        info(f"从已发布 Skill 补全参数: {applied_skills}")

    # ── 检查必填参数 ──
    missing = [k for k in _REQUIRED_NAMELIST_KEYS if k not in params]
    if missing:
        return json.dumps({
            "status": "failed",
            "error": f"缺少必填参数: {missing}",
            "hint": "请至少提供 max_dom, start_year/month/day/hour, end_year/month/day/hour",
        }, ensure_ascii=False)

    # ── 自动计算嵌套位置（i_parent_start/j_parent_start）──
    if "center_lat" in params and "center_lon" in params and "dx" in params:
        try:
            from app.functions.domain_geometry import compute_all_nest_positions
            _md = int(params.get("max_dom", 1))
            _dx_list = params.get("dx", [27000])
            if isinstance(_dx_list, (int, float)): _dx_list = [_dx_list] * _md
            _dy_list = params.get("dy", [27000])
            if isinstance(_dy_list, (int, float)): _dy_list = [_dy_list] * _md
            _ew_list = params.get("e_we", [100])
            if isinstance(_ew_list, (int, float)): _ew_list = [_ew_list] * _md
            _es_list = params.get("e_sn", [100])
            if isinstance(_es_list, (int, float)): _es_list = [_es_list] * _md
            _pr_list = params.get("parent_grid_ratio", [1])
            if isinstance(_pr_list, (int, float)): _pr_list = [_pr_list] * _md

            _i_starts, _j_starts = compute_all_nest_positions(
                max_dom=_md,
                dx_list=_dx_list, dy_list=_dy_list,
                e_we_list=_ew_list, e_sn_list=_es_list,
                ratio_list=_pr_list,
                ref_lat=float(params.get("ref_lat", 30.57)),
                ref_lon=float(params.get("ref_lon", 104.07)),
                truelat1=float(params.get("truelat1", 30.0)),
                truelat2=float(params.get("truelat2", 60.0)),
                stand_lon=float(params.get("stand_lon", 104.07)),
                center_lat=float(params["center_lat"]),
                center_lon=float(params["center_lon"]),
            )
            params["i_parent_start"] = _i_starts
            params["j_parent_start"] = _j_starts
            provenance.set(
                "i_parent_start",
                _i_starts,
                "derived",
                source_id="domain_geometry.compute_all_nest_positions",
                reason="根据投影、中心经纬度和嵌套网格自动计算",
            )
            provenance.set(
                "j_parent_start",
                _j_starts,
                "derived",
                source_id="domain_geometry.compute_all_nest_positions",
                reason="根据投影、中心经纬度和嵌套网格自动计算",
            )
            info("已自动计算嵌套位置 i_parent_start/j_parent_start")
        except Exception as e:
            warn(f"嵌套位置自动计算失败（使用预设/默认值）: {e}")

    # ── 未知参数：警告而非拒绝，移除后继续 ──
    _known_with_meta = _KNOWN_NAMELIST_KEYS | {"center_lat", "center_lon"}
    unknown = [k for k in params if k not in _known_with_meta]
    if unknown:
        import difflib
        for _uk in unknown:
            _close = difflib.get_close_matches(_uk, _KNOWN_NAMELIST_KEYS, n=1, cutoff=0.6)
            _msg = f"忽略未知参数: {_uk}"
            if _close:
                _msg += f"（是否想用 {_close[0]}？WRF 列表参数用数组格式，如 dx=[27000,9000,...]）"
            warn(_msg)
        for _uk in unknown:
            params.pop(_uk)

    # ── 确认必备参数（场景预设应已提供，此处兜底）──

    resolved_config_version_id = new_config_version_id()
    wps_config_version_id = new_config_version_id()
    wps_out_dir = _default_config_version_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        "wps_namelist",
        wps_config_version_id,
    )
    wrf_out_dir = _default_config_version_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        "wrf_namelist",
        resolved_config_version_id,
    )

    max_dom = int(params.get("max_dom", 1))

    # ── 构建完整的模板变量表 ──
    def _il(vals, pad=None):
        """Format int list."""
        if isinstance(vals, (int, float)):
            vals = [int(vals)] * max_dom
        vals = list(vals)
        if pad:
            return ", ".join(f"{v:0{pad}d}" for v in vals)
        return ", ".join(str(v) for v in vals)

    def _fl(vals, ndigits=1):
        """Format float list with N decimal places."""
        if isinstance(vals, (int, float)):
            vals = [float(vals)] * max_dom
        return ", ".join(f"{v:.{ndigits}f}".rstrip("0").rstrip(".") if "." in f"{v:.{ndigits}f}" else f"{v:.{ndigits}f}" for v in vals)

    def _bl(vals):
        """Format bool list."""
        if isinstance(vals, bool):
            vals = [vals] * max_dom
        return ", ".join(".true." if v else ".false." for v in vals)

    def _ql(vals):
        """Format quoted string list."""
        if isinstance(vals, str):
            vals = [vals] * max_dom
        return ", ".join(f"'{v}'" for v in vals)

    def _pd(v, default):
        """Per-domain: expand single value to list or use provided list."""
        if v is None:
            return default
        if isinstance(v, list):
            return v[:max_dom] if len(v) >= max_dom else (v * max_dom)[:max_dom]
        return [v] * max_dom

    # 从 params 取各域值，单个值自动展开为 max_dom 长度
    sx = params.get("start_year", [2025])
    sm = params.get("start_month", [1])
    sd = params.get("start_day", [1])
    sh = params.get("start_hour", [0])
    ex = params.get("end_year", [2025])
    em = params.get("end_month", [1])
    ed = params.get("end_day", [1])
    eh = params.get("end_hour", [3])

    dx_list = _pd(params.get("dx"), [27000])
    dy_list = _pd(params.get("dy"), [27000])
    e_we_list = _pd(params.get("e_we"), [100])
    e_sn_list = _pd(params.get("e_sn"), [100])
    e_vert_list = _pd(params.get("e_vert"), 45)
    parent_id_list = [1] + list(range(1, max_dom))
    grid_id_list = list(range(1, max_dom + 1))
    pgr_list = _pd(params.get("parent_grid_ratio"), [1])
    # parent_time_step_ratio 从 parent_grid_ratio 派生
    _pgr_val = pgr_list[1] if max_dom > 1 and isinstance(pgr_list, list) and len(pgr_list) > 1 else 1
    ptsr_list = [1] + [_pgr_val] * (max_dom - 1)
    ips_list = _pd(params.get("i_parent_start"), [1])
    jps_list = _pd(params.get("j_parent_start"), [1])
    true_list = [True] * max_dom
    hi = _pd(params.get("history_interval"), 60)
    fpo = _pd(params.get("frames_per_outfile"), 1)

    run_days = params.get("run_days", 0)
    run_hours = params.get("run_hours", 3)

    # 物理方案
    mp = _pd(params.get("mp_physics"), 6)
    cu = _pd(params.get("cu_physics"), 1)
    ralw = _pd(params.get("ra_lw_physics"), 4)
    rasw = _pd(params.get("ra_sw_physics"), 4)
    bl = _pd(params.get("bl_pbl_physics"), 2)
    sf = _pd(params.get("sf_sfclay_physics"), 2)
    lsm = _pd(params.get("sf_surface_physics"), 2)
    urban = _pd(params.get("sf_urban_physics"), 0)
    radt = _pd(params.get("radt"), 1)
    bldt = _pd(params.get("bldt"), 0)
    cudt = _pd(params.get("cudt"), 5)

    diff_opt = _pd(params.get("diff_opt"), 1)
    km_opt = _pd(params.get("km_opt"), 4)
    khdif = _pd(params.get("khdif"), 0)
    kvdif = _pd(params.get("kvdif"), 0)
    moist_adv = _pd(params.get("moist_adv_opt"), 1)
    scalar_adv = _pd(params.get("scalar_adv_opt"), 1)

    time_step = params.get("time_step", 60)
    interval_seconds = params.get("interval_seconds", 21600)
    p_top = params.get("p_top_requested", 5000)
    nml = params.get("num_metgrid_levels", 38)
    nmsl = params.get("num_metgrid_soil_levels", 4)
    e_vert_single = e_vert_list[0] if isinstance(e_vert_list, list) else e_vert_list
    dzbot = params.get("dzbot", 20)
    dzstretch_s = params.get("dzstretch_s", 1.2)

    # 记录所有真正参与渲染的回退值。已有来源记录不会被覆盖。
    provenance.ensure_defaults({
        "max_dom": max_dom,
        "dx": dx_list,
        "dy": dy_list,
        "e_we": e_we_list,
        "e_sn": e_sn_list,
        "e_vert": e_vert_single,
        "parent_grid_ratio": pgr_list,
        "i_parent_start": ips_list,
        "j_parent_start": jps_list,
        "history_interval": hi,
        "frames_per_outfile": fpo,
        "run_days": run_days,
        "run_hours": run_hours,
        "time_step": time_step,
        "interval_seconds": interval_seconds,
        "p_top_requested": p_top,
        "num_metgrid_levels": nml,
        "num_metgrid_soil_levels": nmsl,
        "mp_physics": mp,
        "cu_physics": cu,
        "ra_lw_physics": ralw,
        "ra_sw_physics": rasw,
        "bl_pbl_physics": bl,
        "sf_sfclay_physics": sf,
        "sf_surface_physics": lsm,
        "sf_urban_physics": urban,
        "radt": radt,
        "bldt": bldt,
        "cudt": cudt,
        "diff_opt": diff_opt,
        "km_opt": km_opt,
        "khdif": khdif,
        "kvdif": kvdif,
        "moist_adv_opt": moist_adv,
        "scalar_adv_opt": scalar_adv,
        "dzbot": dzbot,
        "dzstretch_s": dzstretch_s,
    })
    for _key, _value in {
        "max_dom": max_dom,
        "dx": dx_list,
        "dy": dy_list,
        "e_we": e_we_list,
        "e_sn": e_sn_list,
        "e_vert": e_vert_single,
        "parent_grid_ratio": pgr_list,
        "i_parent_start": ips_list,
        "j_parent_start": jps_list,
        "history_interval": hi,
        "frames_per_outfile": fpo,
        "run_days": run_days,
        "run_hours": run_hours,
        "time_step": time_step,
        "interval_seconds": interval_seconds,
        "p_top_requested": p_top,
        "num_metgrid_levels": nml,
        "num_metgrid_soil_levels": nmsl,
        "mp_physics": mp,
        "cu_physics": cu,
        "ra_lw_physics": ralw,
        "ra_sw_physics": rasw,
        "bl_pbl_physics": bl,
        "sf_sfclay_physics": sf,
        "sf_surface_physics": lsm,
        "sf_urban_physics": urban,
    }.items():
        provenance.update_value(_key, _value)

    # ── FDDA 自动修正 ──
    _obs_opts = _pd(params.get("obs_nudge_opt"), [0])
    _fdda_end_vals = _pd(params.get("fdda_end"), [0.0])
    _total_hours = (params.get("run_days", 0) * 24
                    + params.get("run_hours", 3)
                    + params.get("run_minutes", 0) / 60.0
                    + params.get("run_seconds", 0) / 3600.0)
    for _i in range(max_dom):
        if _i < len(_obs_opts) and _obs_opts[_i] and _i < len(_fdda_end_vals) and float(_fdda_end_vals[_i]) <= 0:
            _fdda_end_vals[_i] = float(_total_hours)

    vars_dict = {
        # time_control
        "run_days": str(run_days),
        "run_hours": str(run_hours),
        "run_minutes": str(params.get("run_minutes", 0)),
        "run_seconds": str(params.get("run_seconds", 0)),
        "start_year": _il(sx),
        "start_month": _il(sm, pad=2),
        "start_day": _il(sd, pad=2),
        "start_hour": _il(sh, pad=2),
        "end_year": _il(ex),
        "end_month": _il(em, pad=2),
        "end_day": _il(ed, pad=2),
        "end_hour": _il(eh, pad=2),
        "interval_seconds": str(interval_seconds),
        "input_from_file": _bl(true_list),
        "history_interval": _il(hi),
        "frames_per_outfile": _il(fpo),
        "restart": ".false.",
        "restart_interval": str(interval_seconds),
        "io_form_history": str(params.get("io_form_history", 2)),
        "io_form_restart": str(params.get("io_form_restart", 2)),
        "io_form_input": str(params.get("io_form_input", 2)),
        "io_form_boundary": str(params.get("io_form_boundary", 2)),
        "auxinput11_interval": _il(_pd(params.get("auxinput11_interval"), [30])),
        "auxinput11_end_h": _fl(_fdda_end_vals, 1),
        "io_form_auxinput11": str(params.get("io_form_auxinput11", 2)),
        # domains
        "time_step": str(time_step),
        "time_step_fract_num": "0",
        "time_step_fract_den": "1",
        "i_parent_start": _il(ips_list),
        "j_parent_start": _il(jps_list),
        "e_we": _il(e_we_list),
        "e_sn": _il(e_sn_list),
        "max_dom": str(max_dom),
        "e_vert": str(e_vert_single),
        "dzbot": str(dzbot),
        "dzstretch_s": str(dzstretch_s),
        "vert_refine_method": str(params.get("vert_refine_method", 0)),
        "p_top_requested": str(p_top),
        "num_metgrid_levels": str(nml),
        "num_metgrid_soil_levels": str(nmsl),
        "dx": _il(dx_list),
        "dy": _il(dy_list),
        "grid_id": _il(grid_id_list),
        "parent_id": _il(parent_id_list),
        "parent_grid_ratio": _il(pgr_list),
        "parent_time_step_ratio": _il(ptsr_list),
        "feedback": str(params.get("feedback", 1)),
        "smooth_option": str(params.get("smooth_option", 0)),
        # physics
        "mp_physics": _il(mp),
        "cu_physics": _il(cu),
        "ra_lw_physics": _il(ralw),
        "ra_sw_physics": _il(rasw),
        "bl_pbl_physics": _il(bl),
        "sf_sfclay_physics": _il(sf),
        "sf_surface_physics": _il(lsm),
        "radt": _il(radt),
        "bldt": _il(bldt),
        "cudt": _il(cudt),
        "icloud": str(params.get("icloud", 1)),
        "num_land_cat": str(params.get("num_land_cat", 21)),
        "sf_urban_physics": _il(urban),
        "chem_opt": str(params.get("chem_opt", 0)),
        "isfflx": str(params.get("isfflx", 1)),
        "ifsnow": str(params.get("ifsnow", 1)),
        "surface_input_source": str(params.get("surface_input_source", 1)),
        "shcu_physics": _il(_pd(params.get("shcu_physics"), [0])),
        "mp_zero_out": str(params.get("mp_zero_out", 0)),
        "cu_rad_feedback": ".true." if params.get("cu_rad_feedback", True) else ".false.",
        "sf_ocean_physics": str(params.get("sf_ocean_physics", 0)),
        # dynamics
        "diff_opt": _il(diff_opt),
        "km_opt": _il(km_opt),
        "diff_6th_opt": _il(_pd(params.get("diff_6th_opt"), 0)),
        "diff_6th_factor": _fl(_pd(params.get("diff_6th_factor"), 0.12)),
        "base_temp": str(params.get("base_temp", 290)),
        "damp_opt": str(params.get("damp_opt", 0)),
        "zdamp": _fl(_pd(params.get("zdamp"), 5000)),
        "dampcoef": _fl(_pd(params.get("dampcoef"), 0.2)),
        "khdif": _il(khdif),
        "kvdif": _il(kvdif),
        "non_hydrostatic": _bl(_pd(params.get("non_hydrostatic"), True)),
        "moist_adv_opt": _il(moist_adv),
        "scalar_adv_opt": _il(scalar_adv),
        # fdda
        "obs_nudge_opt": _il(_obs_opts),
        "fdda_start": _fl(_pd(params.get("fdda_start"), [0.0])),
        "fdda_end": _fl(_fdda_end_vals),
        "obs_nudge_wind": _il(_pd(params.get("obs_nudge_wind"), [0])),
        "obs_coef_wind": ", ".join(str(float(v)) for v in _pd(params.get("obs_coef_wind"), [0.0006])),
        "obs_nudge_temp": _il(_pd(params.get("obs_nudge_temp"), [0])),
        "obs_nudge_mois": _il(_pd(params.get("obs_nudge_mois"), [0])),
        "obs_rinxy": _fl(_pd(params.get("obs_rinxy"), [300.0])),
        "obs_rinsig": _fl(_pd(params.get("obs_rinsig"), [0.005])),
        "obs_twindo": _fl(_pd(params.get("obs_twindo"), [0.5])),
        "max_obs": str(params.get("max_obs", 150)),
        "obs_ionf": _il(_pd(params.get("obs_ionf"), [2])),
        "obs_idynin": _il(_pd(params.get("obs_idynin"), [0])),
        "obs_dtramp": _fl(_pd(params.get("obs_dtramp"), [0.0])),
        "obs_ipf_in4dob": ".true." if params.get("obs_ipf_in4dob", True) else ".false.",
        "obs_ipf_errob": ".true." if params.get("obs_ipf_errob", True) else ".false.",
        "obs_ipf_nudob": ".true." if params.get("obs_ipf_nudob", True) else ".false.",
        # bdy_control
        "spec_bdy_width": str(params.get("spec_bdy_width", 5)),
        "specified": ".true.",
        # namelist_quilt
        "nio_tasks_per_group": str(params.get("nio_tasks_per_group", 0)),
        "nio_groups": str(params.get("nio_groups", 1)),
        # wps
        "start_date": _ql([f"{_y:04d}-{_m:02d}-{_d:02d}_{_h:02d}:00:00"
                          for _y, _m, _d, _h in zip(
                              _pd(sx, [2025]), _pd(sm, [1]), _pd(sd, [1]), _pd(sh, [0])
                          )]) if isinstance(_pd(sx, [2025]), list) else _ql(""),
        "end_date": _ql([f"{_y:04d}-{_m:02d}-{_d:02d}_{_h:02d}:00:00"
                        for _y, _m, _d, _h in zip(
                            _pd(ex, [2025]), _pd(em, [1]), _pd(ed, [1]), _pd(eh, [3])
                        )]) if isinstance(_pd(ex, [2025]), list) else _ql(""),
        "geog_data_res": _ql(["default"] * max_dom),
        "dx_wps": str(dx_list[0] if isinstance(dx_list, list) and dx_list else 27000),
        "dy_wps": str(dy_list[0] if isinstance(dy_list, list) and dy_list else 27000),
        "map_proj": params.get("map_proj", "lambert"),
        "ref_lat": str(params.get("ref_lat", 30.57)),
        "ref_lon": str(params.get("ref_lon", 104.07)),
        "truelat1": str(params.get("truelat1", 30.0)),
        "truelat2": str(params.get("truelat2", 60.0)),
        "stand_lon": str(params.get("stand_lon", 104.07)),
        "geog_data_path": params.get("geog_data_path", "/home/user/Build_WRF/WPS_GEOG"),
    }

    # ── 渲染模板 ──
    from app.services.namelist_renderer import _FALLBACK_WPS, _FALLBACK_INPUT

    def _render(template: str, vars_dict: dict) -> str:
        result = template
        for var_name, var_value in vars_dict.items():
            placeholder = "{{ " + var_name + " }}"
            result = result.replace(placeholder, str(var_value))
        return result

    wps_content = _render(_FALLBACK_WPS, vars_dict)
    input_content = _render(_FALLBACK_INPUT, vars_dict)

    # ── 写入文件 ──
    wps_path = wps_out_dir / "namelist.wps"
    input_path = wrf_out_dir / "namelist.input"
    wps_path.write_text(wps_content.replace("\r\n", "\n"), encoding="utf-8")
    input_path.write_text(input_content.replace("\r\n", "\n"), encoding="utf-8")
    wps_provenance_path = provenance.write(wps_out_dir / "provenance.json")
    wrf_provenance_path = provenance.write(wrf_out_dir / "provenance.json")

    wps_artifact_id, registered_wps_config_version_id = _register_config_artifact_and_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        config_version_id=wps_config_version_id,
        parent_config_version_id=parent_wps_config_version_id or None,
        artifact_id="",
        name="WPS namelist",
        config_type="wps_namelist",
        artifact_type="wps_namelist",
        files=[wps_path],
        source_tool="generate_namelist",
        metadata={
            "provenance_path": str(wps_provenance_path),
            "max_dom": max_dom,
            "dx": dx_list,
            "dy": dy_list,
        },
    )
    registered_artifact_id, registered_config_version_id = _register_config_artifact_and_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        config_version_id=resolved_config_version_id,
        parent_config_version_id=parent_wrf_config_version_id or None,
        artifact_id="",
        name="WRF namelist",
        config_type="wrf_namelist",
        artifact_type="wrf_namelist",
        files=[input_path],
        source_tool="generate_namelist",
        metadata={
            "provenance_path": str(wrf_provenance_path),
            "max_dom": max_dom,
            "dx": dx_list,
            "dy": dy_list,
            "time_step": time_step,
            "applied_skills": applied_skills,
        },
    )

    # 检查未替换的占位符
    import re
    unresolved_wps = re.findall(r'\{\{\s*(\w+)\s*\}\}', wps_content)
    unresolved_input = re.findall(r'\{\{\s*(\w+)\s*\}\}', input_content)
    unresolved = unresolved_wps + unresolved_input

    result = {
        "config_dirs": {
            "wps_namelist": str(wps_out_dir),
            "wrf_namelist": str(wrf_out_dir),
        },
        "artifact_id": registered_artifact_id,
        "config_version_id": registered_config_version_id,
        "wps_artifact_id": wps_artifact_id,
        "wps_config_version_id": registered_wps_config_version_id,
        "files": [str(wps_path), str(input_path)],
        "provenance_paths": {
            "wps_namelist": str(wps_provenance_path),
            "wrf_namelist": str(wrf_provenance_path),
        },
        "applied_skills": applied_skills,
        "params_used": {
            "max_dom": max_dom,
            "dx": dx_list,
            "dy": dy_list,
            "time_step": time_step,
            "physics": {
                "mp_physics": mp,
                "cu_physics": cu,
                "ra_lw_physics": ralw,
                "ra_sw_physics": rasw,
                "bl_pbl_physics": bl,
                "sf_sfclay_physics": sf,
                "sf_surface_physics": lsm,
            },
        },
    }
    if unresolved:
        warn(f"namelist 未替换占位符: {unresolved}")
        result["status"] = "succeeded"
        result["warning"] = (
            f"namelist.input 中存在未替换的占位符: {unresolved}。"
            "WRF 可能无法正确解析这些参数，请检查 params_json 是否包含所有必需参数。"
        )
    result.setdefault("status", "succeeded")
    return json.dumps(result, ensure_ascii=False)


# ── 工具 9. 校验 namelist 配置 ─────────────────────────────────────────────

VALIDATE_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "workflow_step_id": {"type": "string", "description": "当前配置校验 WorkflowStep ID"},
        "wps_config_version_id": {"type": "string", "description": "待校验的 WPS ConfigVersion ID"},
        "wrf_config_version_id": {"type": "string", "description": "待校验的 WRF ConfigVersion ID"},
    },
    "required": [
        "project_id",
        "conversation_id",
        "simulation_case_id",
        "workflow_step_id",
        "wps_config_version_id",
        "wrf_config_version_id",
    ],
}


@tool(name="validate_namelist_config", show_result=True)
@log_tool("校验 namelist 配置")
def _handle_validate_namelist_config(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    wps_config_version_id: str,
    wrf_config_version_id: str = "",
) -> str:
    """程序化校验 namelist 配置的所有硬性约束。

    在运行 WRF 前必须调用此工具，确保配置不违反 WRF 嵌套/物理/稳定性规则。

    Args:
        wps_config_version_id: 本次生成的 WPS 配置版本。
        wrf_config_version_id: 可选的 WRF 配置版本；为空时只校验 WPS。
    """
    # info("[tool calling]: validate_namelist_config")
    import json
    from app.common.artifact import ArtifactManager
    from app.common.simulation_case import SimulationCaseManager
    from app.functions.namelist_pair_validation import validate_namelist_pair

    expected_types = {wps_config_version_id: "wps_namelist"}
    if wrf_config_version_id:
        expected_types[wrf_config_version_id] = "wrf_namelist"
    try:
        config_statuses: dict[str, str] = {}
        for config_version_id, expected_type in expected_types.items():
            config_version = get_config_version(
                project_id,
                conversation_id,
                simulation_case_id,
                config_version_id,
            )
            if config_version is None:
                raise ValueError(f"ConfigVersion 不存在: {config_version_id}")
            if config_version.config_type != expected_type:
                raise ValueError(
                    f"ConfigVersion {config_version_id} 类型应为 {expected_type}。"
                )
            config_statuses[config_version_id] = config_version.lifecycle_status
        for config_version_id in expected_types:
            if config_statuses[config_version_id] != "active":
                begin_config_version_validation(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    config_version_id,
                )
    except ValueError as exc:
        return json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)

    try:
        def _config_file_path(config_version_id: str) -> Path:
            config_version = get_config_version(
                project_id,
                conversation_id,
                simulation_case_id,
                config_version_id,
            )
            if config_version is None:
                raise ValueError(f"ConfigVersion 不存在: {config_version_id}")
            for artifact_id in config_version.config_artifact_ids:
                artifact = ArtifactManager.get_artifact(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    artifact_id,
                )
                if artifact is None:
                    continue
                for location in artifact.locations:
                    if location.get("kind") != "local_file":
                        continue
                    path = Path(str(location.get("path") or ""))
                    if path.is_file():
                        return path
            raise ValueError(f"ConfigVersion {config_version_id} 未关联可读取的本地配置文件。")

        simulation_case = SimulationCaseManager.get_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        if simulation_case is None:
            raise ValueError(f"SimulationCase 不存在: {simulation_case_id}")
        metadata = simulation_case.metadata or {}
        wps_path = _config_file_path(wps_config_version_id)
        if wrf_config_version_id:
            result = validate_namelist_pair(
                wps_path, _config_file_path(wrf_config_version_id),
                hard_constraints=metadata.get("hard_constraints"),
                success_criteria=metadata.get("success_criteria"),
                environment_snapshot=metadata.get("environment_snapshot"),
                domain_requirement=metadata.get("domain_requirement"),
            )
        else:
            from app.functions.namelist_pair_validation import validate_wps_namelist
            result = validate_wps_namelist(
                wps_path,
                environment_snapshot=metadata.get("environment_snapshot"),
                domain_requirement=metadata.get("domain_requirement"),
            )
    except Exception as exc:
        result = {
            "valid": False,
            "errors": [{"category": "syntax", "message": str(exc)}],
            "warnings": [],
            "error_count": 1,
            "warning_count": 0,
        }

    # 校验失败时附加 error_analyzer 修复建议
    if result.get("errors"):
        try:
            from app.functions.error_analyzer import analyze_tool_error
            analysis = analyze_tool_error(
                "validate_namelist_config",
                "; ".join(
                    str(item.get("message", item))
                    if isinstance(item, dict)
                    else str(item)
                    for item in result["errors"]
                ),
                {
                    "errors": [
                        item.get("message", str(item))
                        if isinstance(item, dict)
                        else str(item)
                        for item in result["errors"]
                    ],
                    "wps_config_version_id": wps_config_version_id,
                    "wrf_config_version_id": wrf_config_version_id,
                },
            )
            if analysis.get("suggested_fix") or analysis.get("suggested_params"):
                result["_error_analysis"] = {
                    "category": analysis["category"],
                    "severity": analysis["severity"],
                    "fix": analysis["suggested_fix"],
                    "suggested_params": analysis["suggested_params"],
                }
        except Exception:
            pass

    passed = bool(result.get("valid"))
    validation_artifact_id = new_artifact_id()
    report_dir = StateManager._resolve(
        project_id,
        "conversations",
        conversation_id,
        "simulation_cases",
        simulation_case_id,
        "artifacts",
        "config_validation",
        validation_artifact_id,
    )
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / "validation.json"
    report_payload = {
        "config_version_ids": list(expected_types),
        "validator": "validate_namelist_config",
        "passed": passed,
        "result": result,
    }
    report_path.write_text(
        json.dumps(report_payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    validation_artifact = register_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id=validation_artifact_id,
        name="WRF namelist validation report",
        artifact_type="wrf_namelist_validation",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(report_path)}],
        lifecycle_status="available",
        source={"tool": "validate_namelist_config"},
        metadata={
            "config_version_ids": list(expected_types),
            "passed": passed,
        },
    )
    try:
        config_versions = []
        for config_version_id in expected_types:
            if config_statuses.get(config_version_id) == "active":
                config_version = get_config_version(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    config_version_id,
                )
            else:
                config_version = record_config_version_validation(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    config_version_id,
                    validation_artifact.artifact_id,
                    passed=passed,
                )
                if passed and config_version is not None:
                    config_version = activate_config_version(
                        project_id,
                        conversation_id,
                        simulation_case_id,
                        config_version_id,
                    )
            if config_version is None:
                raise ValueError(f"ConfigVersion 不存在: {config_version_id}")
            config_versions.append(config_version.to_dict())
    except ValueError as exc:
        return json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)

    result.update({
        "status": "succeeded" if passed else "failed",
        "validation_artifact_id": validation_artifact.artifact_id,
        "config_versions": config_versions,
    })
    return json.dumps(result, ensure_ascii=False, indent=2)


# ── 工具 10. 预检远程环境 ──────────────────────────────────────────────

CHECK_REMOTE_ENV_SCHEMA = {
    "type": "object",
    "properties": {},
    "required": [],
}


@tool(name="check_remote_env", show_result=True)
@log_tool("预检远程环境")
def _handle_check_remote_env(
    project_id: str = "",
    conversation_id: str = "",
    simulation_case_id: str = "",
) -> str:
    """预检远程 WRF 环境，并可将结果保存到当前 SimulationCase。"""
    # info("[tool calling]: check_remote_env")

    from app.functions.check_remote_env import check_remote_env

    result = check_remote_env()
    if result.get("status") != "ok" or not simulation_case_id:
        return json.dumps(result, ensure_ascii=False, indent=2, default=str)

    if not project_id or not conversation_id:
        return json.dumps(
            {
                "status": "error",
                "error": "保存环境快照时必须同时提供 project_id、conversation_id 和 simulation_case_id。",
                "result": result,
            },
            ensure_ascii=False,
            indent=2,
        )

    from datetime import datetime
    from app.common.simulation_case import SimulationCaseManager

    snapshot = {
        "checked_at": datetime.now().isoformat(),
        "source_tool": "check_remote_env",
        "software": result.get("check_items", {}).get("software", {}),
        "paths": result.get("check_items", {}).get("paths", {}),
        "era5_data": result.get("check_items", {}).get("era5_data", {}),
        "vtable": result.get("check_items", {}).get("vtable", {}),
        "wps_executables": result.get("check_items", {}).get("wps_executables", {}),
        "wrf_executables": result.get("check_items", {}).get("wrf_run_dir", {}),
    }
    try:
        updated_case = SimulationCaseManager.update_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
            {"metadata": {"environment_snapshot": snapshot}},
        )
    except Exception as exc:
        return json.dumps(
            {
                "status": "error",
                "error": f"环境预检已完成，但保存 SimulationCase 快照失败: {exc}",
                "result": result,
            },
            ensure_ascii=False,
            indent=2,
        )

    result["environment_snapshot_saved"] = bool(updated_case)
    result["simulation_case_id"] = simulation_case_id
    return json.dumps(result, ensure_ascii=False, indent=2, default=str)


# ── SSH 连接辅助（供工作流管理工具复用） ─────────────────────────────
def _ssh_connect():
    """建立 SSH 连接，返回 (exe, wrf_run_dir)。"""
    from app.services.ssh_skill_client import get_shared_client
    import yaml
    cfg_path = _V4_ROOT / "config" / "user_config.yaml"
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    wrf_cfg = raw.get("wrf", {})
    wrf_home = wrf_cfg.get("home", "/home/user/Build_WRF")
    wrf_run_sub = wrf_cfg.get("wrf_run_dir", "WRF/test/em_real")
    exe = get_shared_client()
    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={mp_bin}:$PATH && "
    return exe, f"{wrf_home}/{wrf_run_sub}"


# ── 工具 11. 下载 WRF SoftwareRun 输出到本地 ─────────────────────────

COLLECT_WRF_OUTPUTS_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "software_run_id": {"type": "string", "description": "SoftwareRun ID"},
        "local_dir": {"type": "string", "description": "本地保存目录，可选"},
        "delete_remote_after_collect": {
            "type": "boolean",
            "description": "本地下载并登记 Artifact 成功后是否删除本次远程运行目录，默认 true",
        },
    },
    "required": ["project_id", "conversation_id", "simulation_case_id", "software_run_id"],
}


# 去掉 \\?\ 长路径前缀，还原普通路径（仅用于展示/返回）。
def _plain_wrf_path(path: Path) -> Path:
    text = str(path)
    if text.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + text[len("\\\\?\\UNC\\"):])
    if text.startswith("\\\\?\\"):
        return Path(text[4:])
    return path


# 返回 Artifact 中真实存在的本地位置（带 \\?\ 前缀，供本地文件系统操作使用）。
def _artifact_local_paths(artifact) -> list[Path]:
    from app.common.artifact import _filesystem_path

    paths: list[Path] = []
    for location in artifact.locations:
        if location.get("kind") not in {"local_file", "local_directory"}:
            continue
        value = location.get("path")
        if not isinstance(value, str) or not value:
            continue
        fs_path = _filesystem_path(Path(value))
        if fs_path.exists():
            paths.append(fs_path)
    return paths


# 判断一个 Artifact 的本地位置中是否已经包含 wrfout。
def _artifact_contains_wrfout(artifact) -> bool:
    for path in _artifact_local_paths(artifact):
        if path.is_file() and path.name.startswith("wrfout_d0"):
            return True
        if path.is_dir() and next(path.rglob("wrfout_d0*"), None) is not None:
            return True
    return False


# 查找 SoftwareRun 已关联且确实可用的本地 WRF 输出 Artifact。
def _find_local_wrf_output_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run,
):
    from app.common.artifact import ArtifactManager

    artifact_ids = list(reversed(software_run.output_artifact_ids))
    for artifact_id in artifact_ids:
        artifact = ArtifactManager.get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if (
            artifact is not None
            and artifact.artifact_type == "wrf_output"
            and _artifact_contains_wrfout(artifact)
        ):
            return artifact
    return None


# 返回幂等收集结果，避免远程目录已清理后被误报为下载失败。
def _already_collected_wrf_payload(software_run_id: str, artifact) -> str:
    return json.dumps(
        {
            "status": "ok",
            "collect_status": "already_collected",
            "software_run_id": software_run_id,
            "artifact_id": artifact.artifact_id,
            "local_paths": [str(_plain_wrf_path(path)) for path in _artifact_local_paths(artifact)],
            "message": "本地 WRF 输出 Artifact 已存在；远程目录无需再次收集。",
        },
        ensure_ascii=False,
    )


# 根据产物体积计算远程 TAR 归档允许的最长时间。
def _wrf_archive_timeout(bundle_bytes: int) -> int:
    """按最低 10 MiB/s 的归档速度预估，并留出两倍时间与 5 分钟余量。"""
    estimated = int(max(bundle_bytes, 0) / (10 * 1024 * 1024) * 2 + 300)
    return min(7200, max(900, estimated))


@tool(name="collect_wrf_outputs", show_result=True)
@log_tool("收集 WRF 输出")
def _handle_collect_wrf_outputs(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    local_dir: str = "",
    delete_remote_after_collect: bool = True,
) -> str:
    """将 WRF SoftwareRun 对应的远程运行目录下载到本地。
    包括 wrfout 文件、rsl 日志、namelist 等。使用 tar 单连接传输避免频繁 SSH 调用导致断网。"""
    # info("[tool calling]: collect_wrf_outputs")
    software_run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if software_run is None:
        return json.dumps({"status": "failed", "error": f"SoftwareRun 不存在: {software_run_id}"}, ensure_ascii=False)
    if not _valid_remote_id(software_run_id):
        return json.dumps({"status": "failed", "error": f"software_run_id 不能用于远程路径: {software_run_id}"}, ensure_ascii=False)
    existing_local_artifact = _find_local_wrf_output_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run,
    )
    try:
        exe, wrf_run = _ssh_connect()
    except Exception as e:
        if existing_local_artifact is not None:
            return _already_collected_wrf_payload(software_run_id, existing_local_artifact)
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    metadata = software_run.metadata if isinstance(software_run.metadata, dict) else {}
    remote_dirs = metadata.get("remote_dirs") if isinstance(metadata.get("remote_dirs"), dict) else {}
    remote_run_dir = (
        str(remote_dirs.get("remote_run_dir") or metadata.get("remote_run_dir") or "")
        or f"{wrf_run}/runs/{software_run_id}"
    )
    remote_wrf_dir = str(remote_dirs.get("wrf_run_dir") or f"{remote_run_dir}/wrf")
    remote_wps_dir = str(
        remote_dirs.get("wps_archive_dir")
        or remote_dirs.get("wps_dir")
        or f"{remote_run_dir}/wps"
    )
    ec, out, _ = exe.execute(f"test -d {remote_run_dir} && echo OK || echo MISSING")
    if "MISSING" in out:
        if existing_local_artifact is not None:
            return _already_collected_wrf_payload(software_run_id, existing_local_artifact)
        return json.dumps({"status": "failed", "error": f"远程 SoftwareRun 目录不存在: {remote_run_dir}"}, ensure_ascii=False)

    from pathlib import Path as _Path
    if local_dir:
        local_base = _Path(local_dir)
    else:
        local_base = default_software_run_artifact_dir(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
        )
    local_output = local_base / "wrf_output"
    from app.common.artifact import _filesystem_path

    _fs_output = _filesystem_path(local_output)
    _fs_output.mkdir(parents=True, exist_ok=True)

    remote_stage = f"/tmp/wpagent_wrf/{software_run_id}_{int(time.time())}"
    remote_bundle = f"{remote_stage}/bundle"
    remote_manifest = f"{remote_stage}/manifest.txt"
    remote_archive = f"{remote_stage}/{software_run_id}.tar"
    local_archive = local_output.parent / f"{software_run_id}.tar"
    _fs_archive = _filesystem_path(local_archive)

    try:
        # 1. 远程生成干净 bundle：只收集明确产物的普通文件，不跟随符号链接。
        # 优先使用硬链接，跨文件系统时才复制，避免为大体积 wrfout 重复写盘。
        wrf_patterns = (
            "wrfout_d0*",
            "wrfrst_d0*",
            "rsl.error.*",
            "rsl.out.*",
            "wrf_stdout.log",
            "namelist.input",
            "OBS_DOMAIN*",
        )
        wps_patterns = (
            "namelist.wps",
            "geogrid.log",
            "ungrib.log",
            "metgrid.log",
        )
        collect_script = f"""
set -eu
stage={shlex.quote(remote_stage)}
bundle={shlex.quote(remote_bundle)}
manifest={shlex.quote(remote_manifest)}
rm -rf "$stage"
mkdir -p "$bundle/wrf" "$bundle/wps"
: > "$manifest"
collect_dir() {{
  label="$1"
  dir="$2"
  shift 2
  [ -d "$dir" ] || return 0
  for pattern in "$@"; do
    find "$dir" -maxdepth 1 -type f -name "$pattern" -print0
  done | sort -zu | while IFS= read -r -d '' file; do
    name="$(basename "$file")"
    ln "$file" "$bundle/$label/$name" 2>/dev/null || cp -p "$file" "$bundle/$label/$name"
    printf '%s/%s\\n' "$label" "$name" >> "$manifest"
  done
}}
collect_dir wrf {shlex.quote(remote_wrf_dir)} {' '.join(shlex.quote(p) for p in wrf_patterns)}
collect_dir wps {shlex.quote(remote_wps_dir)} {' '.join(shlex.quote(p) for p in wps_patterns)}
sort -u "$manifest" -o "$manifest"
count="$(wc -l < "$manifest" | tr -d ' ')"
[ "$count" -gt 0 ] || {{ echo "NO_OUTPUT_FILES"; exit 20; }}
bundle_bytes="$(du -sb "$bundle" | cut -f1)"
printf 'COUNT=%s\\nBUNDLE_BYTES=%s\\n' "$count" "$bundle_bytes"
"""
        info("下载: 远程生成 WRF 输出清单")
        ec, prepare_out, prepare_err = exe.execute(
            f"bash -lc {shlex.quote(collect_script)}",
            timeout=3600,
        )
        if ec != 0:
            update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run_id,
                metadata={
                    "collect_status": "failed",
                    "collect_error": f"remote bundle failed: {prepare_err or prepare_out}",
                    "remote_run_dir": remote_run_dir,
                    "remote_wrf_dir": remote_wrf_dir,
                    "remote_wps_dir": remote_wps_dir,
                },
            )
            return json.dumps({"status": "failed", "error": f"远程输出清单生成失败: {prepare_err or prepare_out}"}, ensure_ascii=False)

        bundle_stats: dict[str, int] = {}
        for line in prepare_out.splitlines():
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            if value.strip().isdigit():
                bundle_stats[key.strip()] = int(value.strip())
        total_remote = bundle_stats.get("COUNT", 0)
        bundle_bytes = bundle_stats.get("BUNDLE_BYTES", 0)
        if total_remote <= 0 or bundle_bytes <= 0:
            update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run_id,
                metadata={
                    "collect_status": "failed",
                    "collect_error": "remote output bundle is empty",
                    "remote_manifest_path": remote_manifest,
                    "remote_archive_path": remote_archive,
                },
            )
            return json.dumps({"status": "failed", "error": "远程输出清单为空"}, ensure_ascii=False)

        # NetCDF 通常难以再次压缩。使用无压缩 TAR 可显著缩短准备时间，
        # 并按实际产物体积动态放宽远程命令超时。
        archive_timeout = _wrf_archive_timeout(bundle_bytes)
        archive_script = f"""
set -eu
tar -C {shlex.quote(remote_bundle)} -cf {shlex.quote(remote_archive)} -T {shlex.quote(remote_manifest)}
archive_size="$(stat -c%s {shlex.quote(remote_archive)})"
printf 'ARCHIVE_BYTES=%s\\n' "$archive_size"
"""
        info(
            f"下载: 远程打包 WRF 输出（无压缩 TAR，timeout={archive_timeout}s）"
        )
        ec, archive_out, archive_err = exe.execute(
            f"bash -lc {shlex.quote(archive_script)}",
            timeout=archive_timeout,
        )
        if ec != 0:
            update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run_id,
                metadata={
                    "collect_status": "failed",
                    "collect_error": f"remote archive failed: {archive_err or archive_out}",
                    "remote_manifest_path": remote_manifest,
                    "bundle_bytes": bundle_bytes,
                    "archive_timeout_seconds": archive_timeout,
                },
            )
            return json.dumps(
                {"status": "failed", "error": f"远程 TAR 打包失败: {archive_err or archive_out}"},
                ensure_ascii=False,
            )
        archive_bytes = 0
        for line in archive_out.splitlines():
            if line.startswith("ARCHIVE_BYTES="):
                value = line.split("=", 1)[1].strip()
                archive_bytes = int(value) if value.isdigit() else 0
        if archive_bytes <= 0:
            return json.dumps(
                {"status": "failed", "error": "远程 TAR 归档为空"},
                ensure_ascii=False,
            )

        _, manifest_preview, _ = exe.execute(f"head -200 {shlex.quote(remote_manifest)} 2>/dev/null")
        manifest_files = [line.strip() for line in manifest_preview.splitlines() if line.strip()]

        # 2. 下载单个 TAR 归档（一次 SSH 连接），带进度回调。
        info(f"下载: 传输 TAR 归档 ({archive_bytes / 1024 / 1024:.1f}MB)")
        emit("download_start", {"software_run_id": software_run_id, "total_bytes": archive_bytes})

        def _format_bytes(size: int | float) -> str:
            value = float(max(size, 0))
            for unit in ("B", "KB", "MB", "GB", "TB"):
                if value < 1024 or unit == "TB":
                    return f"{value:.0f}{unit}" if unit == "B" else f"{value:.1f}{unit}"
                value /= 1024
            return f"{value:.1f}TB"

        def _progress_bar(percent: float, width: int = 20) -> str:
            safe_percent = min(100.0, max(0.0, percent))
            filled = int(round(width * safe_percent / 100.0))
            return "#" * filled + "-" * (width - filled)

        def _dl_progress(transferred, total):
            # 限频：最多每 0.5s emit 一次，避免事件洪泛拖慢 JSONL。
            _now = time.time()
            if _now - _dl_progress._last_emit < 0.5:
                return
            _dl_progress._last_emit = _now
            percent = round(transferred / total * 100, 1) if total else 0
            emit("download_progress", {
                "transferred": transferred, "total": total,
                "percent": percent,
            })
            should_log = (
                percent >= 100
                or percent - _dl_progress._last_logged_percent >= 5
                or _now - _dl_progress._last_log >= 2
            )
            if should_log:
                elapsed = max(_now - _dl_progress._started_at, 0.001)
                speed = transferred / elapsed
                suffix = " done" if percent >= 100 else f" {_format_bytes(speed)}/s"
                info(
                    f"[REMOTE] action=download file={json.dumps(local_archive.name, ensure_ascii=False)} "
                    f"[{_progress_bar(percent)}] {percent:.1f}% "
                    f"{_format_bytes(transferred)} / {_format_bytes(total)}{suffix}"
                )
                _dl_progress._last_logged_percent = percent
                _dl_progress._last_log = _now
        _dl_progress._last_emit = 0.0
        _dl_progress._last_log = 0.0
        _dl_progress._last_logged_percent = -100.0
        _dl_progress._started_at = time.time()

        ok = exe.download_file(remote_archive, _fs_archive, progress_callback=_dl_progress)
        if not ok:
            emit("download_progress", {"transferred": 0, "total": 0, "percent": -1})
            error = getattr(exe, "last_transfer_error", "") or "下载压缩包失败"
            update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run_id,
                metadata={
                    "collect_status": "failed",
                    "collect_error": error,
                    "remote_manifest_path": remote_manifest,
                    "remote_archive_path": remote_archive,
                    "remote_output_manifest_preview": manifest_files[:50],
                    "remote_output_count": total_remote,
                    "remote_archive_bytes": archive_bytes,
                },
            )
            return json.dumps({"status": "failed", "error": error}, ensure_ascii=False)
        emit("download_progress", {"transferred": archive_bytes, "total": archive_bytes, "percent": 100})
        info(
            f"[REMOTE] action=download file={json.dumps(local_archive.name, ensure_ascii=False)} "
            f"[{_progress_bar(100)}] 100.0% "
            f"{_format_bytes(archive_bytes)} / {_format_bytes(archive_bytes)} done"
        )
        local_archive_bytes = _fs_archive.stat().st_size if _fs_archive.exists() else 0
        if local_archive_bytes != archive_bytes:
            update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run_id,
                metadata={
                    "collect_status": "failed",
                    "collect_error": (
                        f"archive size mismatch: remote={archive_bytes}, "
                        f"local={local_archive_bytes}"
                    ),
                    "remote_archive_path": remote_archive,
                },
            )
            return json.dumps({
                "status": "failed",
                "error": "TAR 归档大小校验失败",
                "remote_archive_bytes": archive_bytes,
                "local_archive_bytes": local_archive_bytes,
            }, ensure_ascii=False)

        # 3. 本地解压（逐个处理成员，替换 Windows 不兼容字符）。
        import shutil
        import tarfile
        info("下载: 本地解压")
        if _fs_output.exists():
            shutil.rmtree(_fs_output)
        _fs_output.mkdir(parents=True, exist_ok=True)
        with tarfile.open(_fs_archive, "r:*") as tar:
            for _m in tar.getmembers():
                _m.name = _m.name.replace(":", "_").replace("?", "_").replace("*", "_")
                tar.extract(_m, _fs_output, filter="data")

        # 4. 清理远程临时 staging 文件。
        exe.execute(f"rm -rf {shlex.quote(remote_stage)} 2>/dev/null")

        # 5. 列出已下载文件，并做基本完整性校验。
        downloaded = sorted(
            str(p.relative_to(_fs_output)) for p in _fs_output.rglob("*") if p.is_file()
        )
        wrfout_files = [path for path in downloaded if path.replace("\\", "/").split("/")[-1].startswith("wrfout_d0")]
        if len(downloaded) != total_remote or not wrfout_files:
            update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run_id,
                metadata={
                    "collect_status": "failed",
                    "collect_error": "downloaded files do not match remote manifest",
                    "remote_output_count": total_remote,
                    "downloaded_count": len(downloaded),
                    "wrfout_count": len(wrfout_files),
                    "remote_output_manifest_preview": manifest_files[:50],
                },
            )
            return json.dumps({
                "status": "failed",
                "error": "本地解压文件数或 wrfout 校验失败",
                "remote_output_count": total_remote,
                "downloaded_count": len(downloaded),
                "wrfout_count": len(wrfout_files),
            }, ensure_ascii=False)

        summary = {
            "status": "ok",
            "software_run_id": software_run_id,
            "output_dir": str(local_output),
            "remote_run_dir": remote_run_dir,
            "remote_wrf_dir": remote_wrf_dir,
            "remote_wps_dir": remote_wps_dir,
            "total_remote": total_remote,
            "downloaded": len(downloaded),
            "wrfout_count": len(wrfout_files),
            "archive_bytes": archive_bytes,
            "bundle_bytes": bundle_bytes,
            "archive_timeout_seconds": archive_timeout,
            "files": downloaded[:50],
            "remote_manifest_preview": manifest_files[:50],
            "remote_cleanup_status": "not_requested",
        }
        artifact = register_software_run_output_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
            workflow_step_id=software_run.workflow_step_id,
            name=f"WRF output for {software_run_id}",
            description="WRF wrfout、rsl 日志和 namelist 本地归档。",
            artifact_type="wrf_output",
            local_path=str(local_output),
            remote_path=remote_run_dir,
            metadata={
                "total_remote": total_remote,
                "downloaded": len(downloaded),
                "wrfout_count": len(wrfout_files),
                "archive_bytes": archive_bytes,
                "bundle_bytes": bundle_bytes,
                "archive_timeout_seconds": archive_timeout,
                "remote_wrf_dir": remote_wrf_dir,
                "remote_wps_dir": remote_wps_dir,
                "remote_output_manifest_preview": manifest_files[:50],
                "files_preview": downloaded[:50],
            },
        )
        summary["artifact_id"] = artifact.artifact_id

        collection_step_id = ""
        for step in list_workflow_steps(project_id, conversation_id, simulation_case_id):
            if step.title == "wrf-output-collection":
                collection_step_id = step.workflow_step_id
                if step.lifecycle_status in {"pending", "blocked"}:
                    update_workflow_step_status(
                        project_id,
                        conversation_id,
                        simulation_case_id,
                        step.workflow_step_id,
                        "running",
                        status_reason="WRF 输出收集已开始。",
                    )
                refreshed_step = WorkflowStepManager.get_workflow_step(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    step.workflow_step_id,
                )
                if (
                    refreshed_step is not None
                    and refreshed_step.lifecycle_status in {"pending", "running", "blocked"}
                ):
                    update_workflow_step_status(
                        project_id,
                        conversation_id,
                        simulation_case_id,
                        step.workflow_step_id,
                        "completed",
                        status_reason=(
                            f"WRF 输出收集完成：{len(wrfout_files)} 个 wrfout，"
                            f"本地 Artifact 为 {artifact.artifact_id}。"
                        ),
                    )
                refreshed_step = WorkflowStepManager.get_workflow_step(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    step.workflow_step_id,
                )
                if refreshed_step is not None:
                    WorkflowStepManager.update_workflow_step(
                        project_id,
                        conversation_id,
                        simulation_case_id,
                        step.workflow_step_id,
                        {
                            "output_artifact_ids": list(dict.fromkeys([
                                *refreshed_step.output_artifact_ids,
                                artifact.artifact_id,
                            ])),
                        },
                    )
                break

        remote_cleanup_status = "skipped"
        remote_cleanup_error = ""
        safe_remote_run = remote_run_dir == f"{wrf_run}/runs/{software_run_id}"
        if delete_remote_after_collect:
            if downloaded and artifact.artifact_id and safe_remote_run:
                cleanup_ec, _, cleanup_err = exe.execute(f"rm -rf {remote_run_dir} 2>/dev/null")
                if cleanup_ec == 0:
                    remote_cleanup_status = "deleted"
                else:
                    remote_cleanup_status = "failed"
                    remote_cleanup_error = cleanup_err or "remote cleanup command failed"
            elif not safe_remote_run:
                remote_cleanup_status = "blocked"
                remote_cleanup_error = f"refuse to delete unexpected remote path: {remote_run_dir}"
            else:
                remote_cleanup_status = "skipped"
                remote_cleanup_error = "downloaded file list or artifact_id is empty"
        else:
            remote_cleanup_status = "not_requested"

        update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
            metadata={
                "output_artifact_id": artifact.artifact_id,
                "local_output_dir": str(local_output),
                "remote_run_dir": remote_run_dir,
                "remote_cleanup_status": remote_cleanup_status,
                "remote_cleanup_error": remote_cleanup_error,
                "collect_status": "completed",
                "collect_error": "",
                "remote_output_count": total_remote,
                "downloaded_count": len(downloaded),
                "wrfout_count": len(wrfout_files),
                "remote_archive_bytes": archive_bytes,
                "bundle_bytes": bundle_bytes,
                "archive_timeout_seconds": archive_timeout,
                "remote_output_manifest_preview": manifest_files[:50],
            },
        )
        summary["remote_cleanup_status"] = remote_cleanup_status
        if collection_step_id:
            summary["completed_workflow_step_id"] = collection_step_id
        simulation_case = SimulationCaseManager.get_simulation_case(
            project_id,
            conversation_id,
            simulation_case_id,
        )
        if simulation_case is not None and simulation_case.active_workflow_step_id:
            summary["active_workflow_step_id"] = simulation_case.active_workflow_step_id
        if remote_cleanup_error:
            summary["remote_cleanup_error"] = remote_cleanup_error
        return json.dumps(summary, ensure_ascii=False)

    except Exception as e:
        update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
            metadata={
                "collect_status": "failed",
                "collect_error": f"下载过程异常: {e}",
                "remote_run_dir": remote_run_dir,
                "remote_wrf_dir": remote_wrf_dir,
                "remote_wps_dir": remote_wps_dir,
            },
        )
        return json.dumps({"status": "error", "error": f"下载过程异常: {e}"}, ensure_ascii=False)
    finally:
        exe.execute(f"rm -rf {shlex.quote(remote_stage)} 2>/dev/null")
        # 清理本地临时 TAR 归档。
        if local_archive.exists():
            local_archive.unlink()


# ── 工具 12. 检查 WRF 作业状态 ──────────────────────────────────────

CHECK_WRF_JOB_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "software_run_id": {"type": "string", "description": "SoftwareRun ID"},
    },
    "required": ["project_id", "conversation_id", "simulation_case_id", "software_run_id"],
}


@tool(name="check_wrf_job", show_result=True)
@log_tool("检查 WRF 作业状态")
def _handle_check_wrf_job(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
) -> str:
    # info("[tool calling]: check_wrf_job")
    """检查远程服务器上 WRF SoftwareRun 的运行状态。如果仍在运行，自动等 5 分钟再返回结果（避免高频轮询）。"""
    software_run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if software_run is None:
        return json.dumps({"status": "failed", "error": f"SoftwareRun 不存在: {software_run_id}"}, ensure_ascii=False)
    if not _valid_remote_id(software_run_id):
        return json.dumps({"status": "failed", "error": f"software_run_id 不能用于远程路径: {software_run_id}"}, ensure_ascii=False)
    try:
        exe, wrf_run = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"})

    remote_run_dir = f"{wrf_run}/runs/{software_run_id}"
    check_dir = f"{remote_run_dir}/wrf"

    ec, out, _ = exe.execute(f"ls {check_dir}/wrfout_d0* 2>/dev/null | wc -l")
    wrfout_count = int(out.strip()) if out.strip().isdigit() else 0

    ec, proc_out, _ = exe.execute(f"pgrep -f 'mpirun.*wrf' 2>/dev/null || echo 'not running'")
    is_running = "not running" not in proc_out

    # ── 自动等待 5 分钟（如果作业仍在运行，避免高频轮询） ──
    if is_running:
        info(f"WRF 作业正在运行（{software_run_id}），等待 300 秒后重新检查...")
        emit("progress", {"message": f"等待 300 秒后重新检查 WRF 状态...", "phase": "check_wrf_job"})
        time.sleep(300)

    rsl_tail = ""
    ec, rsl_out, _ = exe.execute(f"tail -30 {check_dir}/rsl.error.0000 2>/dev/null || echo 'no rsl log'")
    if rsl_out.strip() and "no rsl log" not in rsl_out.lower():
        rsl_tail = rsl_out[-3000:]

    crash_signatures = []
    if rsl_tail:
        crash_keywords = ["FATAL", "Segmentation fault", "ABORT", "NaN", "blow", "CFL", "exceeded", "floating point"]
        for kw in crash_keywords:
            if kw.lower() in rsl_tail.lower():
                crash_signatures.append(kw)

    if wrfout_count > 0:
        if is_running:
            status = "running_with_output"
        else:
            status = "completed" if not crash_signatures else "crashed"
    elif is_running:
        status = "running"
    else:
        ec, real_out, _ = exe.execute(f"ls {check_dir}/wrfinput_d01 2>/dev/null && echo 'real_done'")
        has_real_output = "real_done" in real_out
        status = "real_done" if has_real_output else "unknown"

    lifecycle_status = {
        "running": "running",
        "running_with_output": "running",
        "completed": "completed",
        "crashed": "failed",
        "real_done": "running",
        "unknown": software_run.lifecycle_status,
    }.get(status, software_run.lifecycle_status)
    updated_run = update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
        lifecycle_status=lifecycle_status,
        metadata={
            "remote_run_dir": remote_run_dir,
            "remote_status": status,
            "wrfout_count": wrfout_count,
            "process_running": is_running,
            "crash_signatures": crash_signatures,
        },
    ) or software_run

    return json.dumps({
        "status": status,
        "software_run_id": software_run_id,
        "software_run": updated_run.to_dict(),
        "remote_run_dir": remote_run_dir,
        "wrfout_count": wrfout_count,
        "process_running": is_running,
        "crash_signatures": crash_signatures if crash_signatures else None,
        "rsl_tail_last_30": rsl_tail if rsl_tail else None,
        "hint": _JOB_STATUS_HINT.get(status, ""),
    }, ensure_ascii=False)


_JOB_STATUS_HINT = {
    "running": "WRF 正在运行，尚无 wrfout 输出，请稍后再查",
    "running_with_output": "WRF 正在运行，部分 wrfout 已产出",
    "completed": "WRF 已完成，可以下载数据进行分析",
    "crashed": "WRF 已崩溃，建议查看 rsl 日志或调用 diagnose_rsl_log 诊断",
    "real_done": "real.exe 已完成，但 WRF 尚未启动",
    "unknown": "无法确定作业状态，建议手动 ssh_execute 检查",
}


# ── 工具 13. 列出 WRF SoftwareRun 远程目录 ───────────────────────────

LIST_WRF_RUNS_SCHEMA = {
    "type": "object",
    "properties": {
        "software_run_id": {"type": "string", "description": "SoftwareRun ID（可选），留空列出所有远程运行目录"},
    },
    "required": [],
}


@tool(name="list_wrf_runs", show_result=True)
@log_tool("列出 WRF 运行")
def _handle_list_wrf_runs(software_run_id: str = "") -> str:
    """列出远程服务器上所有 WRF 运行目录及其文件统计信息。"""
    # info("[tool calling]: list_wrf_runs")
    if software_run_id and not _valid_remote_id(software_run_id):
        return json.dumps({"status": "failed", "error": f"software_run_id 不能用于远程路径: {software_run_id}"}, ensure_ascii=False)
    try:
        exe, wrf_run = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"})

    if software_run_id:
        glob = f"{wrf_run}/runs/{software_run_id}/"
    else:
        glob = f"{wrf_run}/runs/*/"
    _, out, _ = exe.execute(f"ls -d {glob} 2>/dev/null")
    dirs = [d.strip().rstrip("/") for d in out.split("\n") if d.strip()]

    if not dirs:
        return json.dumps({"status": "ok", "wrf_runs": [], "total_runs": 0})

    wrf_runs = []
    for d in sorted(dirs):
        run_name = d.split("/")[-1]
        _, fcount, _ = exe.execute(f"find {d} -type f 2>/dev/null | wc -l")
        _, size_out, _ = exe.execute(f"du -sh {d} 2>/dev/null | cut -f1")
        _, mod_out, _ = exe.execute(f"stat -c '%y' {d} 2>/dev/null | cut -d. -f1")
        _, wrf_count, _ = exe.execute(f"ls {d}/wrf/wrfout_d0* 2>/dev/null | wc -l")
        wrf_runs.append({
            "name": run_name,
            "remote_run_dir": d,
            "files": int(fcount.strip()) if fcount.strip().isdigit() else 0,
            "size": size_out.strip() or "N/A",
            "last_modified": mod_out.strip() or "N/A",
            "wrfout_files": int(wrf_count.strip()) if wrf_count.strip().isdigit() else 0,
        })

    return json.dumps({
        "status": "ok",
        "wrf_runs": wrf_runs,
        "total_runs": len(wrf_runs),
    }, ensure_ascii=False)


# ── 工具 14. 清理 WRF SoftwareRun 远程目录 ───────────────────────────

CLEANUP_WRF_RUNS_SCHEMA = {
    "type": "object",
    "properties": {
        "software_run_id": {"type": "string", "description": "指定要清理的 SoftwareRun ID，留空则按 keep_last_n 清理旧目录"},
        "keep_last_n": {
            "type": "integer",
            "description": "software_run_id 留空时，保留最近的 N 个远程运行目录，默认 5，设为 0 则全部删除",
        },
        "dry_run": {
            "type": "boolean",
            "description": "仅列出要删除的目录，不实际删除",
        },
    },
    "required": [],
}


@tool(name="cleanup_wrf_runs", show_result=True)
@log_tool("清理 WRF 运行")
def _handle_cleanup_wrf_runs(software_run_id: str = "", keep_last_n: int = 5, dry_run: bool = True) -> str:
    """删除远程服务器上旧的 WRF 运行目录释放磁盘空间。默认先 dry_run 预览。"""
    # info("[tool calling]: cleanup_wrf_runs")
    if software_run_id and not _valid_remote_id(software_run_id):
        return json.dumps({"status": "failed", "error": f"software_run_id 不能用于远程路径: {software_run_id}"}, ensure_ascii=False)
    try:
        exe, wrf_run = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"})

    if software_run_id:
        glob = f"{wrf_run}/runs/{software_run_id}/"
    else:
        glob = f"{wrf_run}/runs/*/"
    _, out, _ = exe.execute(f"ls -d {glob} 2>/dev/null | sort")
    dirs = [d.strip().rstrip("/") for d in out.split("\n") if d.strip()]
    dirs = sorted(set(dirs))

    if not dirs:
        return json.dumps({"status": "ok", "message": "没有 WRF 远程运行目录需要清理"})

    if software_run_id:
        to_delete = dirs
    else:
        dirs.sort()
        to_delete = dirs[:-keep_last_n] if keep_last_n > 0 else dirs

    if not to_delete:
        return json.dumps({"status": "ok", "message": f"只有 {len(dirs)} 个远程运行目录，少于 keep_last_n={keep_last_n}，无需清理"})

    result = {
        "status": "ok",
        "dry_run": dry_run,
        "total_runs": len(dirs),
        "to_delete": len(to_delete),
        "deleted_dirs": to_delete,
        "freed_space": "",
    }

    total_size = 0
    for d in to_delete:
        _, s, _ = exe.execute(f"du -sb {d} 2>/dev/null | cut -f1")
        if s.strip().isdigit():
            total_size += int(s.strip())

    if total_size > 0:
        if total_size > 1073741824:
            result["freed_space"] = f"{total_size/1073741824:.1f} GB"
        elif total_size > 1048576:
            result["freed_space"] = f"{total_size/1048576:.1f} MB"
        else:
            result["freed_space"] = f"{total_size/1024:.1f} KB"

    if not dry_run:
        for d in to_delete:
            exe.execute(f"rm -rf {d}")
        result["message"] = f"已删除 {len(to_delete)} 个远程运行目录，释放 {result['freed_space']}"
    else:
        result["message"] = f"干运行：将删除 {len(to_delete)} 个远程运行目录，释放 {result['freed_space']}（确认请设置 dry_run=false）"

    return json.dumps(result, ensure_ascii=False)


# ── 工具 15. 快速检查 wrfout ────────────────────────────────────────


# 从文件、目录或 Artifact 位置中筛选符合 domain 和时间的 wrfout。
def _select_wrfout_from_paths(
    paths: list[Path],
    *,
    domain: int,
    time_value: str,
) -> Path | None:
    candidates: list[Path] = []
    for path in paths:
        if path.is_file() and path.name.startswith("wrfout_d0"):
            candidates.append(path)
        elif path.is_dir():
            candidates.extend(item for item in path.rglob("wrfout_d0*") if item.is_file())

    if domain > 0:
        domain_prefix = f"wrfout_d{domain:02d}"
        candidates = [item for item in candidates if item.name.startswith(domain_prefix)]
    if time_value:
        safe_time = time_value.replace(":", "_")
        candidates = [item for item in candidates if safe_time in item.name]
    return sorted(set(candidates), key=lambda item: str(item))[0] if candidates else None


# 按 Artifact、SoftwareRun、当前案例 Artifact、显式路径的顺序解析 wrfout。
def _resolve_local_wrfout(
    *,
    file_path: str,
    domain: int,
    time_value: str,
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_id: str,
    software_run_id: str,
) -> tuple[Path | None, str]:
    from app.common.artifact import ArtifactManager

    scoped = bool(project_id and conversation_id and simulation_case_id)
    artifacts = []
    if artifact_id:
        if not scoped:
            return None, "使用 artifact_id 时必须提供 project_id、conversation_id 和 simulation_case_id"
        artifact = ArtifactManager.get_artifact(
            project_id, conversation_id, simulation_case_id, artifact_id
        )
        if artifact is None:
            return None, f"Artifact 不存在: {artifact_id}"
        artifacts.append(artifact)
    elif software_run_id:
        if not scoped:
            return None, "使用 software_run_id 时必须提供完整生命周期范围"
        software_run = get_software_run(
            project_id, conversation_id, simulation_case_id, software_run_id
        )
        if software_run is None:
            return None, f"SoftwareRun 不存在: {software_run_id}"
        for output_artifact_id in reversed(software_run.output_artifact_ids):
            artifact = ArtifactManager.get_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                output_artifact_id,
            )
            if artifact is not None and artifact.artifact_type == "wrf_output":
                artifacts.append(artifact)
    elif scoped:
        artifacts = sorted(
            ArtifactManager.list_artifacts(
                project_id,
                conversation_id,
                simulation_case_id,
                artifact_type="wrf_output",
            ),
            key=lambda item: item.created_at,
            reverse=True,
        )

    for artifact in artifacts:
        resolved = _select_wrfout_from_paths(
            _artifact_local_paths(artifact),
            domain=domain,
            time_value=time_value,
        )
        if resolved is not None:
            return resolved, f"artifact:{artifact.artifact_id}"

    if file_path:
        from app.common.artifact import _filesystem_path

        explicit = Path(file_path)
        explicit_paths = [explicit]
        normalized = explicit.with_name(explicit.name.replace(":", "_"))
        if normalized != explicit:
            explicit_paths.append(normalized)
        resolved = _select_wrfout_from_paths(
            [_filesystem_path(path) for path in explicit_paths if _filesystem_path(path).exists()],
            domain=domain,
            time_value=time_value,
        )
        if resolved is not None:
            return resolved, "explicit_path"

    selectors = []
    if artifact_id:
        selectors.append(f"artifact_id={artifact_id}")
    if software_run_id:
        selectors.append(f"software_run_id={software_run_id}")
    if file_path:
        selectors.append(f"file_path={file_path}")
    if domain:
        selectors.append(f"domain=d{domain:02d}")
    if time_value:
        selectors.append(f"time={time_value}")
    detail = ", ".join(selectors) or "未提供可解析的 Artifact、SoftwareRun 或文件路径"
    return None, f"没有找到匹配的本地 wrfout: {detail}"

INSPECT_WRFOUT_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {"type": "string", "description": "Project ID，用于解析 Artifact"},
        "conversation_id": {"type": "string", "description": "Conversation ID，用于解析 Artifact"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID，用于解析 Artifact"},
        "artifact_id": {"type": "string", "description": "wrf_output Artifact ID，优先使用"},
        "software_run_id": {"type": "string", "description": "SoftwareRun ID，用于查找关联输出 Artifact"},
        "file_path": {"type": "string", "description": "已知的本地 wrfout 文件或目录路径（可选）"},
        "domain": {"type": "integer", "description": "域编号（可选，用于快速定位）"},
        "time": {"type": "string", "description": "可选时间，如 2026-05-22_06:00:00"},
    },
    "required": [],
}


@tool(name="inspect_wrfout", show_result=True)
@log_tool("检查 wrfout")
def _handle_inspect_wrfout(
    file_path: str = "",
    domain: int = 0,
    project_id: str = "",
    conversation_id: str = "",
    simulation_case_id: str = "",
    artifact_id: str = "",
    software_run_id: str = "",
    time: str = "",
) -> str:
    """从真实 Artifact 位置解析并快速检查一个本地 wrfout 文件。"""
    # info("[tool calling]: inspect_wrfout")
    p, resolution = _resolve_local_wrfout(
        file_path=file_path,
        domain=domain,
        time_value=time,
        project_id=project_id,
        conversation_id=conversation_id,
        simulation_case_id=simulation_case_id,
        artifact_id=artifact_id,
        software_run_id=software_run_id,
    )
    if p is None:
        return json.dumps(
            {
                "status": "failed",
                "error": resolution,
                "read_only_failure": True,
                "affects_workflow": False,
            },
            ensure_ascii=False,
        )

    try:
        import xarray as xr
        ds = xr.open_dataset(str(p))
        info = {
            "status": "ok",
            "file": p.name,
            "resolved_path": str(_plain_wrf_path(p)),
            "path_resolution": resolution,
            "size_bytes": p.stat().st_size,
            "size_readable": _fmt_size(p.stat().st_size),
            "dimensions": {k: int(v) for k, v in ds.sizes.items()},
            "variables": sorted(ds.data_vars.keys()),
            "coords": sorted(ds.coords.keys()),
            "time_steps": int(ds.sizes.get("Time", 0)),
            "domain": domain or None,
            "num_variables": len(ds.data_vars),
        }
        key_vars = {"T2", "U10", "V10", "PSFC", "RAINC", "RAINNC", "Q2", "TSK", "HFX", "LH", "PBLH"}
        found = [v for v in key_vars if v in ds.data_vars]
        missing = [v for v in key_vars if v not in ds.data_vars]
        info["key_vars_found"] = found
        info["key_vars_missing"] = missing if missing else None

        if "XLAT" in ds.coords or "XLONG" in ds.coords:
            info["lat_range"] = [float(ds.XLAT.min().values), float(ds.XLAT.max().values)]
            info["lon_range"] = [float(ds.XLONG.min().values), float(ds.XLONG.max().values)]

        ds.close()
        return json.dumps(info, ensure_ascii=False, default=str)

    except ImportError:
        return json.dumps({"status": "failed", "error": "需要 xarray 库", "affects_workflow": False})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e), "affects_workflow": False})


def _fmt_size(b: int) -> str:
    if b > 1073741824:
        return f"{b/1073741824:.1f} GB"
    if b > 1048576:
        return f"{b/1048576:.1f} MB"
    return f"{b/1024:.1f} KB"


# ── 工具 16. 诊断 rsl 日志 ──────────────────────────────────────────

DIAGNOSE_RSL_SCHEMA = {
    "type": "object",
    "properties": {
        "run_dir": {
            "type": "string",
            "description": (
                "SoftwareRun ID、WRF 运行目录，或具体 rsl.error/rsl.out 文件路径"
            ),
        },
        "remote": {"type": "boolean", "description": "是否为远程路径，默认 True"},
    },
    "required": ["run_dir"],
}


@tool(name="diagnose_rsl_log", show_result=True)
@log_tool("诊断 rsl 日志")
def _handle_diagnose_rsl_log(run_dir: str, remote: bool = True) -> str:
    """解析 WRF 的 rsl.error.0000 日志，自动识别崩溃原因并给出修复建议。"""
    # info("[tool calling]: diagnose_rsl_log")
    rsl_content = ""
    resolved_path = ""

    if remote:
        try:
            exe, wrf_run = _ssh_connect()
        except Exception as e:
            return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"})
        candidates = _rsl_log_candidates(run_dir, wrf_run)
        for candidate in candidates:
            ec, out, _ = exe.execute(f"cat {shlex.quote(candidate)}")
            if ec == 0:
                resolved_path = candidate
                rsl_content = out
                break
        if not resolved_path:
            return json.dumps(
                {
                    "status": "failed",
                    "error": "未找到可读取的远程 rsl.error.0000 或 rsl.out.0000",
                    "requested_path": run_dir,
                    "checked_paths": candidates,
                    "affects_workflow": False,
                },
                ensure_ascii=False,
            )
    else:
        from pathlib import Path as _P
        candidates = _rsl_log_candidates(run_dir)
        for candidate in candidates:
            p = _P(candidate)
            if p.is_file():
                resolved_path = str(p)
                rsl_content = p.read_text(encoding="utf-8", errors="replace")
                break
        if not resolved_path:
            return json.dumps(
                {
                    "status": "failed",
                    "error": "未找到可读取的本地 rsl.error.0000 或 rsl.out.0000",
                    "requested_path": run_dir,
                    "checked_paths": candidates,
                    "affects_workflow": False,
                },
                ensure_ascii=False,
            )

    if not rsl_content.strip():
        return json.dumps(
            {
                "status": "failed",
                "error": "rsl 日志存在但内容为空",
                "resolved_path": resolved_path,
                "affects_workflow": False,
            },
            ensure_ascii=False,
        )

    findings = []
    missing_files = _extract_missing_runtime_files(rsl_content)
    if missing_files:
        findings.append({
            "signature": "运行目录缺依赖文件",
            "matched_keywords": ["does not exist", "Cannot open file", "No such file or directory"],
            "evidence": missing_files[:5],
            "suggestion": (
                "先检查本次 runs/{software_run_id}/wrf 运行目录和 WRF/run 静态依赖链接，"
                "不要优先修改 radiation、icloud、time_step 等 namelist 物理参数。"
            ),
            "failure_type": "missing_runtime_dependency",
        })
    signatures = [
        (
            "namelist 解析错误",
            "ERROR while reading namelist",
            "Maybe here?",
            (
                "先核对报错参数在目标 WRF Registry/README 中的类型和单位，"
                "尤其检查整数是否误写为浮点数；不能仅凭 Maybe here? 推断参数不受支持。"
            ),
        ),
        ("CFL 不稳定", "cfl", "domain", "d", "增加 e_we/e_sn 或减小 time_step（建议 time_step <= 6*dx_km）"),
        ("NaN 或无穷值", "nan", "floating point", "overflow", "通常是 CFL 不稳定或物理方案不兼容，检查 time_step 和 mp_physics"),
        ("FATAL 错误", "FATAL", "fatal", "ERROR", "具体看 FATAL 后的描述行，常见原因：缺少输入文件、namelist 参数错误"),
        ("分段错误", "segmentation fault", "sigsegv", "可能是内存不足或 MPI 配置问题，尝试减少 MPI 进程数"),
        ("MPI 异常终止", "MPI_ABORT", "mpi_abort", "MPI_ERR", "检查 MPI 进程数是否超出可用核心数，或某个 MPI 进程崩溃"),
        ("HDF5/NetCDF 错误", "NetCDF", "HDF5", "hdf5", "检查 io_form 参数（io_form_history 等），确保使用 netCDF 经典格式"),
        ("real.exe 错误", "input_wrf", "SIMPLE", "mminlu", "通常是 met_em 数据有问题或 namelist 中 num_metgrid_levels 不匹配"),
        ("虚温错误", "tv", "virtual", "T_V", "检查输入数据中的温度变量，可能是数据源问题"),
        ("d01 污染", "d01", "d02", "interpolated", "检查父域嵌套位置 i_parent_start/j_parent_start"),
        ("时间步错误", "timestep", "time_step", "ratio", "检查 time_step 和 parent_time_step_ratio 是否合理"),
        ("地形相关", "terrain", "height", "z", "检查 geog_data_res 和地形数据是否匹配"),
        ("内存不足", "allocate", "memory", "alloc", "减少 e_we/e_sn 或 e_vert，或增加 MPI 进程数"),
    ]

    for sig_name, *kws in signatures:
        keywords = kws[:-1]
        suggestion = kws[-1]
        matches = []
        for kw in keywords:
            for i, line in enumerate(rsl_content.split("\n"), 1):
                if kw.lower() in line.lower():
                    matches.append(f"L{i}: {line.strip()[:200]}")
                    if len(matches) >= 3:
                        break
            if matches:
                break
        if matches:
            findings.append({
                "signature": sig_name,
                "matched_keywords": [kw for kw in keywords if kw.lower() in rsl_content.lower()],
                "evidence": matches[:3],
                "suggestion": suggestion,
            })

    cfl_lines = [l for l in rsl_content.split("\n") if "cfl" in l.lower()]
    cfl_count = len(cfl_lines)
    cfl_domains = set()
    import re as _re
    for l in cfl_lines:
        m = _re.search(r'd\s+(\d+)', l)
        if m:
            cfl_domains.add(int(m.group(1)))

    all_lines = rsl_content.split("\n")
    tail_lines = all_lines[-20:] if len(all_lines) > 20 else all_lines

    result = {
        "status": "ok",
        "resolved_path": resolved_path,
        "total_lines": len(all_lines),
        "cfl_count": cfl_count,
        "cfl_domains": sorted(cfl_domains) if cfl_domains else None,
        "missing_runtime_files": missing_files,
        "findings": findings,
        "tail_20": "\n".join(tail_lines),
        "summary": _diagnosis_summary(findings, cfl_count),
    }

    # 附加 error_analyzer 的修复建议
    try:
        from app.functions.error_analyzer import enhance_rsl_diagnosis
        result = enhance_rsl_diagnosis(result)
    except ImportError:
        pass

    return json.dumps(result, ensure_ascii=False)


def _rsl_log_candidates(run_dir: str, wrf_run_dir: str = "") -> list[str]:
    """把 SoftwareRun ID、目录或日志文件统一解析为候选日志路径。"""
    value = str(run_dir or "").strip().rstrip("/")
    if not value:
        return []
    if re.fullmatch(r"swrun_[A-Za-z0-9_-]+", value):
        if not wrf_run_dir:
            return []
        value = f"{wrf_run_dir.rstrip('/')}/runs/{value}/wrf"
    if re.search(r"[\\/]rsl\.(?:error|out)\.\d+$", value):
        sibling = re.sub(
            r"([\\/])rsl\.(?:error|out)\.\d+$",
            r"\1rsl.out.0000",
            value,
        )
        return list(dict.fromkeys([value, sibling]))
    return [
        f"{value}/rsl.error.0000",
        f"{value}/rsl.out.0000",
        f"{value}/wrf/rsl.error.0000",
        f"{value}/wrf/rsl.out.0000",
    ]


def _extract_missing_runtime_files(rsl_content: str) -> list[str]:
    """Extract explicit missing-file evidence from WRF rsl text."""
    evidence: list[str] = []
    patterns = [
        r"Cannot open file ['\"]([^'\"]+)['\"]",
        r"['\"]([^'\"]+)['\"]\s+does not exist",
        r"\b([A-Za-z0-9_.-]+)\s*:\s*No such file or directory",
    ]
    for line_no, line in enumerate(rsl_content.splitlines(), start=1):
        for pattern in patterns:
            match = re.search(pattern, line, flags=re.IGNORECASE)
            if match:
                name = match.group(1).strip()
                if name and not any(name in item for item in evidence):
                    evidence.append(f"L{line_no}: missing {name} | {line.strip()[:200]}")
                break
    return evidence


def _diagnosis_summary(findings: list, cfl_count: int) -> str:
    if cfl_count > 10:
        return f"严重 CFL 不稳定（{cfl_count} 次），建议减小 time_step 或增大网格尺寸"
    if findings:
        main = findings[0]
        return f"检测到「{main['signature']}」: {main['suggestion']}"
    return "未检测到已知崩溃模式，rsl 日志无明显错误"


# ── 导出工具列表（必须放在所有函数定义之后） ─────────────────────────

WRF_TOOLS = [
    _handle_run_wrf,
    _handle_extract_metrics,
    _handle_guard_check,
    _handle_requirement_check,
    _handle_generate_plots,
    _handle_apply_changes,
    _handle_save_namelist_config,
    # _handle_generate_namelist,  # 旧硬编码生成工具保留源码，不再向 LLM 暴露。
    _handle_validate_namelist_config,
    _handle_check_remote_env,
    _handle_collect_wrf_outputs,
    _handle_check_wrf_job,
    _handle_list_wrf_runs,
    _handle_cleanup_wrf_runs,
    _handle_inspect_wrfout,
    _handle_diagnose_rsl_log,
]
