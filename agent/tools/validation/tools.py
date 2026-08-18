"""验证工具 — Level 1 数据完整性验证。

工具:
  validate_output(project_id, conversation_id, simulation_case_id, software_run_id, stage, scope, stage_params)
    → 统一验证入口, 覆盖 WRF / PALM / (预留 WRF4PALM)

验证流程:
  validate_output()
    ├─ 加载阶段配置 (stage → config)
    ├─ remote scope: SSH → CLI 检查 (ncdump/ls/stat/grep)
    └─ local scope: 本地 → xarray 检查 (变量/NaN/全零)
"""

from __future__ import annotations

from agent.output import info
import copy
from datetime import datetime
import json
from pathlib import Path
from typing import Any

from agno.tools import tool
from agent.output import log_tool
from agent.records.simulation_records import (
    new_artifact_id,
    register_artifact,
    update_workflow_step_status,
)
from agent.records.software_run_records import (
    get_software_run,
    internal_run_index,
    update_software_run,
)
from app.common.artifact import ArtifactManager
from app.common.workflow_step import WorkflowStepManager

_V4_ROOT = Path(__file__).resolve().parents[3]
_WRF_REQUIRED_VALIDATION_LEVELS = ("L1", "L2")


# 确保验证器没有产出检查项时不会被空列表误判为通过。
def _nonempty_check_results(
    check_results: list[dict[str, Any]],
    *,
    level: int,
) -> list[dict[str, Any]]:
    """把“没有执行到任何检查项”转换成明确的验证失败。"""
    if check_results:
        return check_results
    result: dict[str, Any] = {
        "check_name": "checks_present",
        "passed": False,
        "message": "验证器没有生成任何有效检查项，不能判定为通过。",
        "details": {"level": level},
    }
    if level in {2, 3}:
        result["plausibility"] = "implausible"
    return [result]


# ── 验证引擎导入 ──────────────────────────────────────────────────────

from app.functions.validation import (
    run_remote_checks,
    run_local_checks,
    diagnose,
    build_report,
    get_stage_config,
    run_l2_checks,
    run_l3_checks,
)


# ── 工具 Schema ───────────────────────────────────────────────────────

VALIDATE_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "stage": {
            "type": "string",
            "enum": ["wrf", "palm"],
            "description": "验证阶段: wrf (WRF 模拟输出) / palm (PALM 大涡模拟输出)",
        },
        "scope": {
            "type": "string",
            "enum": ["remote", "local"],
            "description": (
                "验证范围:\n"
                "  - level=1: remote (远端 SSH CLI) / local (本地 xarray)\n"
                "  - level=2: 忽略 scope, 始终 local (local_file 可为文件或目录)"
            ),
        },
        "project_id": {
            "type": "string",
            "description": "Project ID",
        },
        "conversation_id": {
            "type": "string",
            "description": "Conversation ID",
        },
        "simulation_case_id": {
            "type": "string",
            "description": "SimulationCase ID",
        },
        "software_run_id": {
            "type": "string",
            "description": "要验证的 SoftwareRun ID",
        },
        "workflow_step_id": {
            "type": "string",
            "description": "当前验证 WorkflowStep ID，由 Runtime 自动提供。",
        },
        "run_index": {
            "type": "integer",
            "description": "内部远程运行编号。通常不用传，系统会从 SoftwareRun.metadata.internal_run_index 读取。",
        },
        "level": {
            "type": "integer",
            "description": "验证等级: 1=数据完整性 (默认) / 2=物理合理性 / 3=交叉验证 / 4=用户自定义验证",
            "default": 1,
        },
        "params_json": {
            "type": "string",
            "description": (
                "可选参数 JSON:\n"
                '  - expected_vars: list[str]  — 期望的关键变量列表 (默认 PALM 标准变量)\n'
                '  - expected_domains: list[int] — 期望的 WRF 域 (默认检测实际存在的域)\n'
                '  - expected_files: int — 最低文件数预期 (默认根据 stage 取合理值)\n'
                '  - local_file: str — local 检查时指定 .nc 文件或输出目录\n'
                '  - local_files: list[str] — L2/L3 指定多个 wrfout 文件\n'
                '  - sample_count_per_domain: int — L2 目录模式下每个 domain 均匀抽样数，默认 5\n'
                '  - checks: list[str] — L2 检查项: surface_fields, profiles, fluxes, turbulence; L3 检查项: surface_temperature, surface_wind, wind_profiles\n'
                '  - obs_path: str — L3 参考数据文件路径 (ERA5 .nc / WRF wrfout)\n'
                '  - check_type: str — L3 对比模式: era5 (WRF默认), palm_vs_wrf (PALM默认), radar (雷达FDDA), custom\n'
                '  - domain: int — L3 ERA5 模式时的 WRF 域编号 (默认 1)\n'
                '  - thresholds: dict — L3 阈值覆盖 (如 {"t2_mae": [2.0, 4.0]})\n'
                '  - results_file: str — L3 custom 模式时, execute_python 产出的结果 JSON 路径\n'
                '  - validation_goal: str — L4 用户自定义验证目标\n'
                '  - method: str — L4 验证方法\n'
                '  - passed: bool — L4 是否通过\n'
                '  - status: str — L4 结论: succeeded / incomplete / failed / blocked\n'
                '  - findings: list|dict — L4 主要发现\n'
                '  - evidence_files: list[str] — L4 证据文件\n'
            ),
        },
    },
    "required": ["project_id", "conversation_id", "simulation_case_id", "software_run_id", "stage", "scope"],
}


@tool(name="validate_output", show_result=True)
@log_tool("模拟输出验证 (L1/L2/L3/L4)")
def _handle_validate_output(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    stage: str,
    scope: str,
    level: int = 1,
    params_json: str = "",
    run_index: int = 0,
    workflow_step_id: str = "",
) -> str:
    """验证指定阶段的模拟输出数据完整性 (Level 1)、物理合理性 (Level 2)、交叉验证 (Level 3) 或用户自定义验证 (Level 4)。

    Level 1 — 数据完整性:
      远程验证 (scope=remote):
        - WRF: 检查 wrfout 文件存在性、大小、ncdump 结构、rsl 日志异常
        - PALM: 检查 .nc 文件存在性、数量、ncdump 结构、RUN_CONTROL 异常
      本地验证 (scope=local):
        - PALM: xarray 打开、变量存在、NaN/Inf、全零检测

    Level 2 — 物理合理性:
      始终在本地执行, 支持单个 NetCDF、文件列表或输出目录。
      目录模式会按 domain 均匀抽取首、中、末等代表时刻并汇总为一份正式报告。
      结果三级判定: plausible / questionable / implausible
      检查项: surface_fields (近地面基础场), profiles (垂直剖面),
      fluxes (通量方向), turbulence (TKE 量级)

    Level 3 — 交叉验证:
      将模拟输出与参考数据对比。三种 check_type:
        - era5 (WRF默认): T2 vs t2m, U10/V10 vs u10/v10, 风廓线
        - palm_vs_wrf (PALM默认): PALM 平均风廓线/位温 vs WRF
        - custom: 通过 execute_python 自定义分析
      结果同样三级判定, 阈值可通过 params_json.thresholds 覆盖。
      若返回 scale_mismatch/status=incomplete, 表示验证方法尺度不匹配,
      需要换用匹配 domain、聚合后对比或 L4 专项验证, 不代表 WRF 已失败。

    Level 4 — 用户自定义验证:
      登记任务特定验证结果。必须提供 validation_goal，并提供 results_file、
      evidence_files、findings 或明确 status/passed 作为证据。
    """
    # info("[tool calling]: validate_output")
    # ── 1. 参数解析 ──────────────────────────────────────────────────
    stage = stage.lower().strip()
    if stage not in ("wrf", "palm"):
        return json.dumps({"status": "failed", "error": f"不支持的阶段: {stage}"}, ensure_ascii=False)

    if scope not in ("remote", "local"):
        return json.dumps({"status": "failed", "error": f"不支持的 scope: {scope}"}, ensure_ascii=False)

    software_run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if software_run is None:
        return json.dumps({"status": "failed", "error": f"SoftwareRun 不存在: {software_run_id}"}, ensure_ascii=False)
    try:
        resolved_run_index = run_index or internal_run_index(software_run)
    except Exception as exc:
        return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)

    if resolved_run_index < 1:
        return json.dumps({"status": "failed", "error": "internal_run_index 必须 >= 1"}, ensure_ascii=False)

    stage_params = {}
    if params_json:
        try:
            stage_params = json.loads(params_json)
        except json.JSONDecodeError as e:
            return json.dumps({"status": "failed", "error": f"params_json 解析失败: {e}"}, ensure_ascii=False)

    stage_config = get_stage_config(stage)
    if not stage_config:
        return json.dumps({"status": "failed", "error": f"阶段配置不存在: {stage}"}, ensure_ascii=False)

    # ── 2x. level=4: 用户自定义验证结果登记 ───────────────────────
    if level == 4:
        report_or_error = _build_l4_report(
            stage=stage,
            scope=scope,
            resolved_run_index=resolved_run_index,
            stage_params=stage_params,
        )
        if isinstance(report_or_error, tuple):
            return json.dumps(report_or_error[1], ensure_ascii=False, indent=2)
        return _persist_validation_report(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run,
            workflow_step_id,
            report_or_error,
            stage=stage,
            scope=scope,
            level=4,
        )

    # ── 2a. level=2: 物理合理性验证 (始终 local) ─────────────────
    if level == 2:
        from app.common.artifact import _filesystem_path

        local_file = stage_params.get("local_file", "")
        local_files = stage_params.get("local_files", [])
        if not local_file and not local_files:
            return json.dumps({
                "status": "failed",
                "error": "Level 2 需要指定 params_json 中的 local_file 或 local_files 参数",
            }, ensure_ascii=False)

        if local_files and (
            not isinstance(local_files, list)
            or not all(isinstance(path, str) and path for path in local_files)
        ):
            return json.dumps({
                "status": "failed",
                "error": "Level 2 的 local_files 必须是非空文件路径列表",
            }, ensure_ascii=False)
        missing_paths = [
            path
            for path in (local_files or [local_file])
            if not _filesystem_path(Path(path)).exists()
        ]
        if missing_paths:
            return json.dumps({
                "status": "failed",
                "error": "部分本地 L2 输入不存在",
                "missing_paths": missing_paths,
            }, ensure_ascii=False)

        l2_checks = stage_params.get("checks", None)
        l2_config = copy.deepcopy(stage_config)
        for option_name in ("domain", "sample_count_per_domain"):
            if option_name in stage_params:
                l2_config.setdefault("local", {})[option_name] = stage_params[option_name]
        l2_input: str | list[str] = local_files or local_file
        check_results = run_l2_checks(l2_input, stage, l2_config, l2_checks)
        check_results = _nonempty_check_results(check_results, level=2)
        first_input = Path((local_files or [local_file])[0])
        check_dir = {
            "trial_dir": str(
                first_input if _filesystem_path(first_input).is_dir() else first_input.parent
            )
        }

        # L2 不经过 diagnose (物理规则不同于 L1 fix 规则)
        implausible = [r for r in check_results if r.get("plausibility") == "implausible"]
        overall_passed = len(implausible) == 0

        extra = {
            "stage_label": stage_config.get("label", stage),
            "check_dir": check_dir["trial_dir"],
        }
        if stage_params:
            extra["params"] = stage_params

        report = build_report(
            stage=stage,
            scope="local",
            trial_index=resolved_run_index,
            check_results=check_results,
            overall_passed=overall_passed,
            extra=extra,
            level=2,
        )
        return _persist_validation_report(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run,
            workflow_step_id,
            report,
            stage=stage,
            scope="local",
            level=2,
        )

    # ── 2c. level=3: 交叉验证 (始终 local) ──────────────────────────
    if level == 3:
        from app.common.artifact import _filesystem_path

        local_file = stage_params.get("local_file", "")
        local_files = stage_params.get("local_files", [])
        check_type = stage_params.get("check_type", "era5" if stage == "wrf" else "palm_vs_wrf")
        obs_path = stage_params.get("obs_path", "")
        results_file = stage_params.get("results_file", "")

        if not local_file and not local_files:
            return json.dumps({
                "status": "incomplete",
                "error": "Level 3 需要指定 local_file 或 local_files 参数",
                "level": 3,
                "next_required_level": "L3",
                "must_continue_validation": True,
                "workflow_step_completion_allowed": False,
                "required_next_inputs": ["local_file|local_files", "obs_path", "check_type", "domain"],
                "recommended_next_skill": "wrf-output-validation",
                "recommended_next_action": (
                    "先从当前 SoftwareRun 的 wrf_output Artifact 解析本地文件，"
                    "再执行 L3；不得把 L3 作为可选项交给用户。"
                ),
            }, ensure_ascii=False)

        if check_type != "custom" and not obs_path:
            return json.dumps({
                "status": "incomplete",
                "error": f"Level 3 ({check_type}) 需要 obs_path 参数",
                "level": 3,
                "next_required_level": "L3",
                "must_continue_validation": True,
                "workflow_step_completion_allowed": False,
                "required_next_inputs": ["obs_path", "check_type", "domain"],
                "recommended_next_skill": "wrf-output-validation",
                "recommended_next_action": (
                    "先查找当前 SimulationCase 已登记的 ERA5、雷达或其它参考数据 Artifact；"
                    "若确实不存在，再加载 data-preparation 补齐参考数据，然后继续 L3。"
                ),
            }, ensure_ascii=False)

        if local_files:
            if stage != "wrf" or check_type != "era5":
                return json.dumps({
                    "status": "failed",
                    "error": "local_files 当前仅用于 WRF 与 ERA5 的多时刻 L3 验证",
                }, ensure_ascii=False)
            if not isinstance(local_files, list) or not all(
                isinstance(path, str) and path for path in local_files
            ):
                return json.dumps({
                    "status": "failed",
                    "error": "local_files 必须是非空文件路径列表",
                }, ensure_ascii=False)
            missing_files = [
                path for path in local_files
                if not _filesystem_path(Path(path)).is_file()
            ]
            if missing_files:
                return json.dumps({
                    "status": "failed",
                    "error": "部分模拟文件不存在",
                    "missing_files": missing_files,
                }, ensure_ascii=False)
            sim_input: str | list[str] = local_files
        else:
            local_path = Path(local_file)
            if not _filesystem_path(local_path).exists():
                return json.dumps({
                    "status": "failed",
                    "error": f"模拟文件或目录不存在: {local_file}",
                }, ensure_ascii=False)
            sim_input = local_file

        if check_type != "custom":
            obs_path_obj = Path(obs_path)
            if not _filesystem_path(obs_path_obj).exists():
                return json.dumps({
                    "status": "failed",
                    "error": f"参考数据文件不存在: {obs_path}",
                }, ensure_ascii=False)

        check_results = run_l3_checks(
            sim_path=sim_input,
            obs_path=obs_path,
            stage=stage,
            stage_config=stage_config,
            check_type=check_type,
            checks=stage_params.get("checks"),
            domain=stage_params.get("domain", 1),
            thresholds=stage_params.get("thresholds"),
            results_file=results_file,
        )
        check_results = _nonempty_check_results(check_results, level=3)

        implausible = [r for r in check_results if r.get("plausibility") == "implausible"]
        scale_mismatch = [
            r for r in check_results
            if r.get("plausibility") == "scale_mismatch"
            or r.get("metrics", {}).get("scale_mismatch")
            or r.get("details", {}).get("scale_context", {}).get("scale_mismatch")
        ]
        overall_passed = len(implausible) == 0 and len(scale_mismatch) == 0

        extra = {
            "stage_label": stage_config.get("label", stage),
            "check_type": check_type,
            "sim_file": sim_input,
            "obs_file": obs_path or "custom",
            "scale_handling_required": bool(scale_mismatch),
        }
        if stage_params:
            extra["params"] = stage_params

        report = build_report(
            stage=stage,
            scope="local",
            trial_index=resolved_run_index,
            check_results=check_results,
            overall_passed=overall_passed,
            extra=extra,
            level=3,
        )
        return _persist_validation_report(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run,
            workflow_step_id,
            report,
            stage=stage,
            scope="local",
            level=3,
        )

    # ── 3a. scope=remote: 远端 CLI 验证 ────────────────────────────
    if scope == "remote":
        try:
            if stage == "wrf":
                exe, check_dir = _connect_wrf(software_run)
            else:
                exe, check_dir = _connect_palm(software_run)
        except Exception as e:
            return json.dumps({
                "status": "failed",
                "error": f"SSH 连接或路径解析失败: {e}",
            }, ensure_ascii=False)

        # 应用 stage_params 到配置 (如 expected_files)
        remote_config = copy.deepcopy(stage_config)
        if "expected_files" in stage_params:
            remote_config.setdefault("remote", {})["min_expected"] = stage_params["expected_files"]

        check_results = run_remote_checks(exe, stage, check_dir, remote_config)

    # ── 3. scope=local: 本地 xarray 验证 ────────────────────────────
    else:
        local_file = stage_params.get("local_file", "")
        if not local_file:
            return json.dumps({
                "status": "failed",
                "error": "local scope 需要指定 params_json 中的 local_file 参数",
            }, ensure_ascii=False)

        from app.common.artifact import _filesystem_path

        local_path = Path(local_file)
        if not _filesystem_path(local_path).exists():
            return json.dumps({
                "status": "failed",
                "error": f"本地文件不存在: {local_file}",
            }, ensure_ascii=False)

        # 应用 stage_params
        local_config = copy.deepcopy(stage_config)
        local_options = local_config.setdefault("local", {})
        for option_name in (
            "expected_vars",
            "expected_files",
            "expected_domains",
            "output_interval_seconds",
        ):
            if option_name in stage_params:
                local_options[option_name] = stage_params[option_name]

        check_results = run_local_checks(local_file, stage, local_config)
        check_dir = {"trial_dir": str(local_path.parent)}

    # ── 4. 诊断 ─────────────────────────────────────────────────────
    check_results = _nonempty_check_results(check_results, level=1)
    enriched = diagnose(stage, check_results)

    # ── 5. 整体判定 ─────────────────────────────────────────────────
    passed = all(r.get("passed", False) for r in enriched)
    # 允许 pass-with-warning: 只有明确 failed 才算不通过
    ambiguous = ["not_all_zero", "size_consistency"]
    failed = [r for r in enriched if not r.get("passed", True) and r["check_name"] not in ambiguous]

    overall_passed = len(failed) == 0

    # ── 6. 构建报告 ─────────────────────────────────────────────────
    extra = {
        "stage_label": stage_config.get("label", stage),
        "check_dir": check_dir.get("trial_dir", ""),
    }
    if stage_params:
        extra["params"] = stage_params

    report = build_report(
        stage=stage,
        scope=scope,
        trial_index=resolved_run_index,
        check_results=enriched,
        overall_passed=overall_passed,
        extra=extra,
    )

    return _persist_validation_report(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run,
        workflow_step_id,
        report,
        stage=stage,
        scope=scope,
        level=1,
    )


# 构建 L4 用户自定义验证报告。
def _build_l4_report(
    *,
    stage: str,
    scope: str,
    resolved_run_index: int,
    stage_params: dict[str, Any],
) -> str | tuple[str, dict[str, Any]]:
    """Build a persisted report for task-specific validation."""
    validation_goal = str(
        stage_params.get("validation_goal")
        or stage_params.get("goal")
        or ""
    ).strip()
    if not validation_goal:
        return "error", {
            "status": "failed",
            "error": "Level 4 需要提供 params_json.validation_goal",
        }

    results_file = str(stage_params.get("results_file") or "").strip()
    result_payload: dict[str, Any] = {}
    if results_file:
        result_path = Path(results_file)
        if not result_path.exists():
            return "error", {
                "status": "failed",
                "error": f"Level 4 results_file 不存在: {results_file}",
            }
        try:
            result_payload = json.loads(result_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            return "error", {
                "status": "failed",
                "error": f"Level 4 results_file 不是有效 JSON: {exc}",
            }

    evidence_files = list(stage_params.get("evidence_files") or [])
    for field_name in ("local_file", "obs_path"):
        value = str(stage_params.get(field_name) or "").strip()
        if value:
            evidence_files.append(value)
    if results_file:
        evidence_files.append(results_file)
    evidence_files = list(dict.fromkeys(str(item) for item in evidence_files if item))

    findings = (
        stage_params.get("findings")
        or result_payload.get("findings")
        or result_payload.get("check_results")
        or []
    )
    passed_value = stage_params.get("passed", result_payload.get("passed"))
    status = str(
        stage_params.get("status")
        or result_payload.get("status")
        or ""
    ).strip().lower()
    if passed_value is None and not status:
        return "error", {
            "status": "failed",
            "error": (
                "Level 4 需要提供 passed/status，或在 results_file 中提供 "
                "passed/status。"
            ),
        }
    if status not in {"succeeded", "incomplete", "failed", "blocked"}:
        if passed_value is True:
            status = "succeeded"
        elif passed_value is False:
            status = "failed"
        else:
            status = "incomplete"
    passed = status == "succeeded"

    if not evidence_files and not findings:
        return "error", {
            "status": "failed",
            "error": "Level 4 需要 evidence_files、findings 或 results_file 作为证据。",
        }

    report = {
        "status": status,
        "passed": passed,
        "stage": stage,
        "scope": scope,
        "level": 4,
        "trial_index": resolved_run_index,
        "validation_goal": validation_goal,
        "method": stage_params.get("method") or result_payload.get("method") or "",
        "check_results": findings,
        "evidence_files": evidence_files,
        "reference_files": stage_params.get("reference_files") or [],
        "thresholds": stage_params.get("thresholds") or {},
        "notes": stage_params.get("notes") or result_payload.get("notes") or "",
        "extra": {
            "params": stage_params,
            "results_file_payload": result_payload,
        },
    }
    return json.dumps(report, ensure_ascii=False, indent=2)


# 找到本次验证应绑定的 WorkflowStep。
def _is_wrf_output_validation_step(step) -> bool:
    """识别中英文标题及 stage 元数据表示的 WRF 输出验证步骤。"""
    title = str(step.title or "").strip().lower().replace("_", "-")
    metadata_stage = str(
        (step.metadata or {}).get("stage") or ""
    ).strip().lower().replace("_", "-")
    skill_refs = {
        str(item).strip().lower().replace("_", "-")
        for item in (step.skill_refs or [])
    }
    return (
        title == "wrf-output-validation"
        or ("wrf" in title and "输出验证" in title)
        or "wrf-output-validation" in skill_refs
        or (
            metadata_stage in {"output-validation", "wrf-output-validation"}
            and "wrf" in title
        )
    )


# 找到本次验证应绑定的 WorkflowStep。
def _resolve_validation_workflow_step_id(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    *,
    stage: str,
    requested_workflow_step_id: str,
    fallback_workflow_step_id: str,
) -> str:
    """Prefer the dedicated output-validation step over the SoftwareRun step."""
    for step in WorkflowStepManager.list_workflow_steps(
        project_id,
        conversation_id,
        simulation_case_id,
    ):
        if stage == "wrf" and _is_wrf_output_validation_step(step):
            return step.workflow_step_id
        if step.title.strip().lower() == f"{stage}-output-validation":
            return step.workflow_step_id

    if requested_workflow_step_id:
        requested_step = WorkflowStepManager.get_workflow_step(
            project_id,
            conversation_id,
            simulation_case_id,
            requested_workflow_step_id,
        )
        if requested_step is not None:
            return requested_workflow_step_id
    return fallback_workflow_step_id


# 汇总 WRF 标准验证等级是否已经形成通过证据。
def _wrf_validation_progress(step) -> dict[str, Any]:
    """从 WorkflowStep.metadata 计算 L1/L2 基础闭环进度。"""
    validation_levels = dict((step.metadata or {}).get("validation_levels") or {})
    completed_levels = [
        level
        for level in _WRF_REQUIRED_VALIDATION_LEVELS
        if bool((validation_levels.get(level) or {}).get("passed", False))
    ]
    missing_levels = [
        level
        for level in _WRF_REQUIRED_VALIDATION_LEVELS
        if level not in completed_levels
    ]
    return {
        "required_validation_levels": list(_WRF_REQUIRED_VALIDATION_LEVELS),
        "completed_validation_levels": completed_levels,
        "missing_validation_levels": missing_levels,
        "next_required_level": missing_levels[0] if missing_levels else None,
        "must_continue_validation": bool(missing_levels),
        "workflow_step_completion_allowed": not missing_levels,
    }


# 根据验证证据自动维护专用验证步骤的生命周期。
def _sync_wrf_validation_step_status(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    step,
    payload: dict[str, Any],
) -> None:
    """L1/L2 未闭环时保持运行或阻塞，全部通过后自动完成步骤。"""
    if not _is_wrf_output_validation_step(step):
        return

    progress = _wrf_validation_progress(step)
    current_status = step.lifecycle_status
    current_passed = bool(payload.get("passed", False))
    current_report_status = str(payload.get("status") or "").lower()

    if progress["workflow_step_completion_allowed"]:
        if current_status in {"pending", "blocked", "completed"}:
            if current_status != "completed":
                update_workflow_step_status(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    step.workflow_step_id,
                    "running",
                    status_reason="WRF L1/L2 基础验证证据已齐全，正在完成验证步骤。",
                )
        if current_status != "completed":
            update_workflow_step_status(
                project_id,
                conversation_id,
                simulation_case_id,
                step.workflow_step_id,
                "completed",
                status_reason="WRF L1、L2 基础验证均已通过。",
            )
        return

    validation_blocked = (
        not current_passed
        or current_report_status in {"failed", "incomplete", "blocked"}
    )
    if validation_blocked:
        if current_status == "completed":
            update_workflow_step_status(
                project_id,
                conversation_id,
                simulation_case_id,
                step.workflow_step_id,
                "running",
                status_reason="新增验证证据未通过，重新打开 WRF 输出验证步骤。",
            )
            current_status = "running"
        if current_status in {"pending", "running"}:
            update_workflow_step_status(
                project_id,
                conversation_id,
                simulation_case_id,
                step.workflow_step_id,
                "blocked",
                status_reason=(
                    f"WRF {progress['next_required_level']} 尚未通过，"
                    "需要恢复或补齐验证证据。"
                ),
            )
        return

    if current_status in {"pending", "blocked", "completed"}:
        update_workflow_step_status(
            project_id,
            conversation_id,
            simulation_case_id,
            step.workflow_step_id,
            "running",
            status_reason=(
                f"WRF 标准验证正在推进，下一等级为 "
                f"{progress['next_required_level']}。"
            ),
        )


# 将验证证据摘要回填到 WorkflowStep。
def _sync_validation_step_metadata(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    *,
    workflow_step_id: str,
    software_run,
    artifact_id: str,
    stage: str,
    scope: str,
    level: int,
    payload: dict[str, Any],
) -> None:
    """Record validation progress without deciding the whole case status."""
    step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )
    if step is None:
        return

    input_artifact_ids: list[str] = []
    for candidate_id in software_run.output_artifact_ids:
        if candidate_id == artifact_id:
            continue
        artifact = ArtifactManager.get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            candidate_id,
        )
        if artifact is None:
            continue
        if artifact.artifact_type.endswith("_output"):
            input_artifact_ids.append(candidate_id)

    validation_levels = dict(step.metadata.get("validation_levels") or {})
    validation_levels[f"L{level}"] = {
        "status": payload.get("status", "failed"),
        "passed": bool(payload.get("passed", False)),
        "artifact_id": artifact_id,
        "scope": scope,
        "stage": stage,
        "validation_goal": payload.get("validation_goal", ""),
        "updated_at": datetime.now().isoformat(),
    }
    WorkflowStepManager.update_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        {
            "input_artifact_ids": list(dict.fromkeys([
                *step.input_artifact_ids,
                *input_artifact_ids,
            ])),
            "metadata": {
                "validation_levels": validation_levels,
                "last_validation_artifact_id": artifact_id,
            },
        },
    )
    updated_step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
    )
    if stage == "wrf" and updated_step is not None:
        _sync_wrf_validation_step_status(
            project_id,
            conversation_id,
            simulation_case_id,
            updated_step,
            payload,
        )


# 保存一次输出验证报告，并把 Artifact 同时关联到 WorkflowStep 和 SoftwareRun。
def _persist_validation_report(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run,
    workflow_step_id: str,
    report: str,
    *,
    stage: str,
    scope: str,
    level: int,
) -> str:
    """Persist every validation attempt, including failed reports, as evidence."""
    try:
        payload = json.loads(report)
    except (json.JSONDecodeError, TypeError):
        payload = {"status": "failed", "error": "验证报告不是有效 JSON"}
        report = json.dumps(payload, ensure_ascii=False, indent=2)

    validation_artifact_id = new_artifact_id()
    report_dir = ArtifactManager.ensure_storage_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        "validation",
        validation_artifact_id,
    )
    report_path = report_dir / "validation.json"
    report_path.write_text(report, encoding="utf-8")

    resolved_step_id = _resolve_validation_workflow_step_id(
        project_id,
        conversation_id,
        simulation_case_id,
        stage=stage,
        requested_workflow_step_id=workflow_step_id,
        fallback_workflow_step_id=software_run.workflow_step_id,
    )
    artifact = register_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id=validation_artifact_id,
        name=f"{stage.upper()} L{level} {scope} validation",
        description="数值模拟输出验证报告；失败报告同样保留作为恢复证据。",
        artifact_type=f"{stage}_output_validation",
        workflow_step_id=resolved_step_id,
        locations=[{"kind": "local_file", "path": str(report_path)}],
        lifecycle_status="available",
        source={"software_run_id": software_run.software_run_id},
        metadata={
            "level": level,
            "scope": scope,
            "passed": bool(payload.get("passed", False)),
            "report_status": payload.get("status", "failed"),
        },
    )
    _sync_validation_step_metadata(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id=resolved_step_id,
        software_run=software_run,
        artifact_id=artifact.artifact_id,
        stage=stage,
        scope=scope,
        level=level,
        payload=payload,
    )
    if artifact.artifact_id not in software_run.output_artifact_ids:
        update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            output_artifact_ids=[
                *software_run.output_artifact_ids,
                artifact.artifact_id,
            ],
        )
    payload["artifact_id"] = artifact.artifact_id
    payload["report_path"] = str(report_path)
    resolved_step = WorkflowStepManager.get_workflow_step(
        project_id,
        conversation_id,
        simulation_case_id,
        resolved_step_id,
    )
    if stage == "wrf" and resolved_step is not None:
        progress = _wrf_validation_progress(resolved_step)
        payload.update(progress)
        payload["recommended_next_skill"] = (
            "wrf-output-validation"
            if progress["must_continue_validation"]
            else None
        )
        next_level = progress["next_required_level"]
        if next_level == "L1":
            payload["required_next_inputs"] = ["current_software_run_output"]
            payload["recommended_next_action"] = (
                "加载 recovery-management 处理当前失败，再重新执行 L1。"
                if not bool(payload.get("passed", False))
                else "继续执行 L1。"
            )
        elif next_level == "L2":
            payload["required_next_inputs"] = ["local_file"]
            payload["recommended_next_action"] = (
                "立即使用当前 SoftwareRun 的本地 wrfout Artifact 执行 L2，"
                "不要先向用户汇报结束。"
            )
        elif next_level == "L3":
            payload["required_next_inputs"] = [
                "local_file",
                "obs_path",
                "check_type",
                "domain",
            ]
            payload["recommended_next_action"] = (
                "立即解析当前案例已有的 ERA5、雷达或其它参考数据 Artifact 并执行 L3；"
                "若参考数据不存在，再加载 data-preparation 补齐。"
            )
        else:
            payload["required_next_inputs"] = []
            payload["recommended_next_action"] = (
                "WRF L1/L2 基础验证已闭环，可按当前 WorkflowStep 进入下一阶段。"
            )
    return json.dumps(payload, ensure_ascii=False, indent=2)


# ── SSH 连接辅助 ──────────────────────────────────────────────────────


def _connect_wrf(software_run):
    """根据 SoftwareRun 记录连接 SSH，并定位本次隔离的 WRF 运行目录。"""
    from app.services.ssh_skill_client import get_shared_client
    import yaml

    cfg_path = _V4_ROOT / "config" / "user_config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    wrf_cfg = cfg.get("wrf", {})

    exe = get_shared_client()
    wrf_home = wrf_cfg.get("home", "/home/user/Project/20260506_WRFAuto_server")
    wrf_run_dir = wrf_cfg.get("wrf_run_dir", "WRF/test/em_real")

    # 设置环境变量 (ncdump 需要 netcdf lib + bin)
    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    nc_bin = f"{wrf_home}/LIBRARIES/netcdf/bin"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={nc_bin}:{mp_bin}:$PATH && "

    remote_run_root = str(software_run.metadata.get("remote_run_dir", "") or "")
    if not remote_run_root:
        remote_run_root = f"{wrf_home}/{wrf_run_dir}/runs/{software_run.software_run_id}"
    trial_dir = f"{remote_run_root}/wrf"
    ec, out, _ = exe.execute(f"test -d {trial_dir} && echo OK || echo MISSING")
    if ec != 0 or "OK" not in out:
        raise FileNotFoundError(
            f"SoftwareRun 远程 WRF 目录不存在: {trial_dir}"
        )

    check_dir = {
        "trial_dir": trial_dir,
        "log_dir": trial_dir,
    }

    return exe, check_dir


def _connect_palm(software_run):
    """根据 SoftwareRun 记录连接 SSH，并定位 PALM 标准输出目录。

    Returns:
        (executor, check_dir)
    """
    from app.functions.provider_palm import _connect as _ssh_connect

    exe, env = _ssh_connect()
    expected_run_dir = (
        f"{env['palm_jobs_dir'].rstrip('/')}/{software_run.software_run_id}"
    )
    remote_run_dir = str(
        software_run.metadata.get("remote_run_dir") or expected_run_dir
    )
    if remote_run_dir != expected_run_dir:
        raise ValueError(
            f"SoftwareRun PALM 目录不符合隔离约定: {remote_run_dir}"
        )
    ec, out, _ = exe.execute(
        f"test -d {remote_run_dir}/OUTPUT && echo OK || echo MISSING"
    )
    if ec != 0 or "OK" not in out:
        raise FileNotFoundError(
            f"SoftwareRun 远程 PALM 输出目录不存在: {remote_run_dir}/OUTPUT"
        )
    check_dir = {
        "run_dir": remote_run_dir,
        "trial_dir": f"{remote_run_dir}/OUTPUT",
        "log_dir": f"{remote_run_dir}/MONITORING",
    }

    return exe, check_dir


# ── 工具列表导出 ─────────────────────────────────────────────────────

VALIDATION_TOOLS = [
    _handle_validate_output,
]
