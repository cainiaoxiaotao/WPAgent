"""WRF 相关工具 — 模拟执行、指标提取、护栏检查、图表生成。"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool, info, warn, detail as _detail
from agent.events import emit

_V4_ROOT = Path(__file__).resolve().parent.parent.parent
"""项目根目录（V4/）"""

# 工具间共享上下文（TrialState）
# generate_namelist 写入 → run_wrf 读取，自动传递 config_dir 等配置
_TRIAL_STATE: dict[str, dict] = {}


def _resolve_case_id(case_id: str) -> str:
    """如 case_id 为空，从项目上下文中读取。

    LLM 不再需要自己编 case_id，系统自动注入 project_id。
    """
    if case_id:
        return case_id
    return _TRIAL_STATE.get("_project_id", case_id)


def _project_trials_dir(project_id: str) -> Path:
    """返回 data/projects/{project_id}/trials/ 路径。"""
    return _V4_ROOT / "data" / "projects" / project_id / "trials"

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


def _active_obs_domains(namelist_text: str) -> list[int]:
    """Return one-based domains whose ``obs_nudge_opt`` value is non-zero."""
    match = re.search(r"obs_nudge_opt\s*=\s*([^/\n]+)", namelist_text, re.IGNORECASE)
    if not match:
        return []
    values = re.findall(r"[-+]?\d+", match.group(1))
    return [index for index, value in enumerate(values, 1) if int(value) != 0]

# ── 工具 1. 执行 WRF 模拟 ─────────────────────────────────────────────

WRF_RUN_SCHEMA = {
    "type": "object",
    "properties": {
        "trial_index": {
            "type": "integer",
            "description": "当前 trial 编号",
        },
        "case_id": {"type": "string", "description": "案例 ID（可选，系统自动填充）"},
        "mode": {
            "type": "string",
            "enum": ["real", "reuse", "mock"],
            "description": "执行模式",
        },
        "config_dir": {
            "type": "string",
            "description": "namelist 配置目录",
        },
    },
    "required": ["trial_index"],
}


@tool(name="run_wrf", show_result=True)
@log_tool("运行 WRF 模拟")
def _handle_run_wrf(
    trial_index: int,
    case_id: str = "",
    mode: str = "real",
    config_dir: str = "",
) -> str:
    """在远程服务器上执行 WPS + WRF 模拟。返回 wrfout 文件列表、域信息、分阶段状态。"""
    case_id = _resolve_case_id(case_id)
    if trial_index < 1:
        return json.dumps({"status": "failed", "error": "trial_index 必须 >= 1"}, ensure_ascii=False)

    # ── 从 TrialState 读取上下文 ──
    state = _TRIAL_STATE.get(case_id, {})
    resolved_config_dir = config_dir or state.get("config_dir", "")

    # ── 幂等保护：同一 (case_id, trial_index, mode) 成功后不再重复执行 ──
    _TRIAL_STATE.setdefault("_tool_cache", {})
    _cache_key = f"run_wrf|{case_id}|{trial_index}|{mode}|{resolved_config_dir}"
    _cached = _TRIAL_STATE["_tool_cache"].get(_cache_key)
    if _cached:
        _detail("缓存: run_wrf 已执行过，返回上次结果")
        return _cached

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
                            return json.dumps({
                                "status": "failed",
                                "error": f"FDDA 预检查失败: {obs_file.name} 格式无效",
                                "details": validation["errors"],
                            }, ensure_ascii=False)
                    elif pending_obs:
                        _detail(
                            f"FDDA d{domain:02d}: 检测到雷达 .obs，WPS 完成后将使用 met_em 自动生成 OBS_DOMAIN"
                        )
                    else:
                        return json.dumps({
                            "status": "failed",
                            "error": (
                                f"FDDA 预检查失败: 缺少 OBS_DOMAIN{domain}01，"
                                "且 config_dir 下没有可转换的雷达 .obs 文件"
                            ),
                        }, ensure_ascii=False)

    result = provider_wrf(
        case_id=case_id,
        mode=mode,
        trial_index=trial_index,
        config_dir=resolved_config_dir,
    )

    if result.status == "succeeded":
        data = result.data
        domains = data.get("wrf", {}).get("wrfout_domains", [])
        wrfout_files = data.get("wrf", {}).get("wrfout_files", [])
        phases = data.get("phases", {})
        _result_json = json.dumps({
            "status": "succeeded",
            "domains": domains,
            "wrfout_count": len(wrfout_files),
            "wrfout_files": wrfout_files,
            "trial_archive": data.get("wrf", {}).get("trial_archive", ""),
            "phase_status": {k: "ok" if v.get("ec") == 0 else "done" for k, v in phases.items()},
            "config_dir_used": resolved_config_dir,
            "message": result.message,
        }, ensure_ascii=False)
        _TRIAL_STATE["_tool_cache"][_cache_key] = _result_json
        return _result_json
    else:
        phases = result.data.get("phases", {}) if result.data else {}
        return json.dumps({
            "status": "failed",
            "error": result.message,
            "phases": phases,
            "config_dir_used": resolved_config_dir,
        }, ensure_ascii=False)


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
    from pathlib import Path
    import re
    td = Path(trial_dir)
    wrfout_files = sorted(td.glob("wrfout_d0*"))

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
    era5_dir = td.parent / "era5"
    era5_available = era5_dir.exists() and any(era5_dir.glob("*.nc"))

    sibling_trials = sorted(td.parent.glob("trial_*"))
    other_trials = [s.name for s in sibling_trials if s.resolve() != td.resolve()]
    has_sibling_trials = bool(other_trials)

    palm_out = td / "palm_output"
    palm_available = palm_out.exists() and any(palm_out.glob("*.nc"))

    palm_input = td / "palm_input"
    palm_input_available = palm_input.exists() and any(palm_input.glob("*.nc"))

    # ── 导入提示词库 ────────────────────────────────────────────────
    from agent.tools.plot_prompts import (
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


# ── 工具 6. 验证 WRF 输出（远程） ──────────────────────────────────────

VALIDATE_WRF_SCHEMA = {
    "type": "object",
    "properties": {
        "wrf_run_dir": {"type": "string", "description": "远程 WRF 运行目录"},
        "wrfout_domains": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "要验证的域编号",
        },
        "case_id": {"type": "string", "description": "案例 ID"},
    },
    "required": ["wrf_run_dir", "wrfout_domains"],
}


@tool(name="validate_wrf", show_result=True)
@log_tool("验证 WRF 输出")
def _handle_validate_wrf(
    wrf_run_dir: str,
    wrfout_domains: list[int],
    case_id: str = "",
) -> str:
    """远程验证 WRF 输出 (包装 validate_wrf)。"""
    case_id = _resolve_case_id(case_id)
    from app.functions.validate_wrf import validate_wrf

    result = validate_wrf(
        wrf_run_dir=wrf_run_dir,
        wrfout_domains=wrfout_domains,
        case_id=case_id,
    )
    if result.status == "succeeded":
        return json.dumps(result.data, ensure_ascii=False, default=str, indent=2)
    return json.dumps({"status": "failed", "error": result.message})


# ── 工具 7. 应用参数修改 ───────────────────────────────────────────────

APPLY_CHANGES_SCHEMA = {
    "type": "object",
    "properties": {
        "current_params_json": {
            "type": "string",
            "description": "当前 wrf_params 的 JSON",
        },
        "changes_json": {
            "type": "string",
            "description": "要应用的修改列表 JSON。格式: [{\"parameter\": \"mp_physics\", \"new_value\": 8, \"confidence\": \"high\", \"rationale\": \"为什么改这个参数\"}]。rationale 为可选字段，记录调参理由。",
        },
    },
    "required": ["current_params_json", "changes_json"],
}


@tool(name="apply_changes", show_result=True)
@log_tool("应用参数修改")
def _handle_apply_changes(current_params_json: str, changes_json: str) -> str:
    """验证并应用 namelist 参数修改。检查不可变参数和 PBL-SFCLAY 配对约束。"""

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

    # 验证
    validation = validate_decision(decision, current_params)
    if not validation["valid"]:
        return json.dumps({
            "status": "rejected",
            "errors": validation["errors"],
            "warnings": validation["warnings"],
        }, ensure_ascii=False)

    # 应用
    new_params = apply_namelist_changes(current_params, changes)
    return json.dumps({
        "status": "applied",
        "changes": changes,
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

GENERATE_NAMELIST_SCHEMA = {
    "type": "object",
    "properties": {
        "case_id": {
            "type": "string",
            "description": "案例 ID（建议传入，用于工具间共享上下文，run_wrf 可自动读取配置）",
        },
        "config_dir": {
            "type": "string",
            "description": "配置写入目录（本地路径），namelist.input 和 namelist.wps 将写入此目录",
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
    "required": ["config_dir", "params_json"],
}


@tool(name="generate_namelist", show_result=True)
@log_tool("生成 namelist")
def _handle_generate_namelist(config_dir: str, params_json: str, case_id: str = "", scenario: str = "") -> str:
    """根据参数生成 namelist.input 和 namelist.wps 配置文件并写入本地目录。

    在调用 run_wrf 之前必须先调用此工具生成配置文件。
    传入 params_json 包含 max_dom, dx, dy, e_we, e_sn 等关键参数。
    可选传入 scenario 加载场景预设（如 chengdu_4nest），params_json 覆盖预设值。"""
    case_id = _resolve_case_id(case_id)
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

    out_dir = Path(config_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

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
        "obs_twindo": _fl(_pd(params.get("obs_twindo"), [30.0])),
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
        "geog_data_path": params.get("geog_data_path", "/home/zuofengtao/Build_WRF/WPS_GEOG"),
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
    wps_path = out_dir / "namelist.wps"
    input_path = out_dir / "namelist.input"
    wps_path.write_text(wps_content.replace("\r\n", "\n"), encoding="utf-8")
    input_path.write_text(input_content.replace("\r\n", "\n"), encoding="utf-8")
    provenance_path = provenance.write(out_dir / "parameter_provenance.json")

    # ── 保存到 TrialState（供 run_wrf 自动读取） ──
    if case_id:
        _TRIAL_STATE[case_id] = {
            "config_dir": str(out_dir),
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
            "parameter_provenance": provenance.to_dict(),
        }

    # 检查未替换的占位符
    import re
    unresolved_wps = re.findall(r'\{\{\s*(\w+)\s*\}\}', wps_content)
    unresolved_input = re.findall(r'\{\{\s*(\w+)\s*\}\}', input_content)
    unresolved = unresolved_wps + unresolved_input

    result = {
        "config_dir": str(out_dir),
        "files": ["namelist.wps", "namelist.input"],
        "provenance_path": provenance_path,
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
        "namelist_json": {
            "type": "string",
            "description": "要校验的 namelist 参数字典 JSON，包含 dx, e_we, e_sn, parent_grid_ratio, time_step, bl_pbl_physics 等",
        },
    },
    "required": ["namelist_json"],
}


@tool(name="validate_namelist_config", show_result=True)
@log_tool("校验 namelist 配置")
def _handle_validate_namelist_config(namelist_json: str) -> str:
    """程序化校验 namelist 配置的所有硬性约束。

    在运行 WRF 前必须调用此工具，确保配置不违反 WRF 嵌套/物理/稳定性规则。

    Args:
        namelist_json: namelist 参数字典的 JSON 字符串
    """
    from app.functions.validate_namelist import validate_namelist_config

    import hashlib, json
    _cache_key = f"validate_namelist|{hashlib.md5(namelist_json.encode()).hexdigest()}"
    _TRIAL_STATE.setdefault("_tool_cache", {})
    _cached = _TRIAL_STATE["_tool_cache"].get(_cache_key)
    if _cached:
        _detail("缓存: 相同 namelist 已校验过，返回上次结果")
        return _cached

    try:
        namelist = json.loads(namelist_json)
    except json.JSONDecodeError as e:
        return json.dumps({"status": "error", "message": f"JSON 解析失败: {e}"}, ensure_ascii=False)

    result = validate_namelist_config(namelist)

    # 校验失败时附加 error_analyzer 修复建议
    if result.get("errors"):
        try:
            from app.functions.error_analyzer import analyze_tool_error
            analysis = analyze_tool_error(
                "validate_namelist_config",
                "; ".join(result["errors"]),
                {"errors": result["errors"], **namelist},
            )
            if analysis.get("suggested_fix") or analysis.get("suggested_params"):
                result["_error_analysis"] = {
                    "category": analysis["category"],
                    "severity": analysis["severity"],
                    "fix": analysis["suggested_fix"],
                    "suggested_params": analysis["suggested_params"],
                }
        except ImportError:
            pass

    _result_str = json.dumps(result, ensure_ascii=False, indent=2)
    _TRIAL_STATE["_tool_cache"][_cache_key] = _result_str
    return _result_str


# ── 工具 10. 预检远程环境 ──────────────────────────────────────────────

CHECK_REMOTE_ENV_SCHEMA = {
    "type": "object",
    "properties": {},
    "required": [],
}


@tool(name="check_remote_env", show_result=True)
@log_tool("预检远程环境")
def _handle_check_remote_env() -> str:
    """预检远程服务器的 WRF 运行环境。返回 ERA5 数据、VTable、WPS/WRF 可执行文件、磁盘空间等结构化信息。"""

    from app.functions.check_remote_env import check_remote_env

    result = check_remote_env()
    return json.dumps(result, ensure_ascii=False, indent=2, default=str)


# ── SSH 连接辅助（供工作流管理工具复用） ─────────────────────────────
def _ssh_connect():
    """建立 SSH 连接，返回 (exe, wrf_run_dir)。"""
    from pathlib import Path as _P
    from app.services.ssh_skill_client import get_shared_client
    import yaml
    cfg_path = _P(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    server_cfg = raw.get("server", {})
    wrf_cfg = raw.get("wrf", {})
    wrf_home = wrf_cfg.get("home", "/home/zuofengtao/Build_WRF")
    wrf_run_sub = wrf_cfg.get("wrf_run_dir", "WRF/test/em_real")
    ssh_alias = server_cfg.get("ssh_alias", "wrf-server")
    exe = get_shared_client(ssh_alias)
    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={mp_bin}:$PATH && "
    return exe, f"{wrf_home}/{wrf_run_sub}"


# ── 工具 11. 下载 Trial 到本地 ──────────────────────────────────────

DOWNLOAD_TRIAL_SCHEMA = {
    "type": "object",
    "properties": {
        "trial_index": {"type": "integer", "description": "trial 编号"},
        "case_id": {"type": "string", "description": "案例 ID（可选，系统自动填充）"},
        "local_dir": {"type": "string", "description": "本地保存目录（可选，默认 data/projects/{project_id}/trials/）"},
    },
    "required": ["trial_index"],
}


@tool(name="download_trial", show_result=True)
@log_tool("下载 Trial")
def _handle_download_trial(trial_index: int, case_id: str = "", local_dir: str = "") -> str:
    """将远程服务器上的 trial 目录下载到本地。
    包括 wrfout 文件、rsl 日志、namelist 等。使用 tar 单连接传输避免频繁 SSH 调用导致断网。"""
    case_id = _resolve_case_id(case_id)
    try:
        exe, wrf_run = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    # 先试新路径 (wrf_run/trials/{case_id}/trial_{index})，找不到则回退旧路径
    remote_trial_new = f"{wrf_run}/trials/{case_id}/trial_{trial_index:03d}" if case_id else ""
    remote_trial_old = f"{wrf_run}/trial_{trial_index:03d}"
    ec, out, _ = exe.execute(f"test -d {remote_trial_new} && echo OK || echo MISSING")
    if "OK" in out:
        remote_trial = remote_trial_new
    else:
        ec, out, _ = exe.execute(f"test -d {remote_trial_old} && echo OK || echo MISSING")
        if "MISSING" in out:
            return json.dumps({"status": "failed", "error": f"远程 trial 目录不存在 (trial_{trial_index:03d})"}, ensure_ascii=False)
        remote_trial = remote_trial_old

    # 统计远程文件数和总大小
    ec, out, _ = exe.execute(f"find {remote_trial} -type f 2>/dev/null | wc -l")
    total_remote = int(out.strip()) if out.strip().isdigit() else 0
    if total_remote == 0:
        return json.dumps({"status": "failed", "error": "远程 trial 目录为空"})

    from pathlib import Path as _Path
    if local_dir:
        local_base = _Path(local_dir)
    elif case_id:
        local_base = _project_trials_dir(case_id)
    else:
        local_base = _V4_ROOT / "data" / "projects" / "unknown" / "trials"
    local_trial = local_base / f"trial_{trial_index:03d}"
    local_trial.mkdir(parents=True, exist_ok=True)

    # ── 单连接 tar 传输（替代逐文件下载，避免频繁 SSH 连接导致断网） ──
    _TRIAL_STATE.setdefault("_tool_cache", {})
    _cache_key_dl = f"download_trial|{remote_trial}"
    _cached_dl = _TRIAL_STATE["_tool_cache"].get(_cache_key_dl)
    if _cached_dl:
        _detail("缓存: trial 已下载过，跳过")
        return _cached_dl

    remote_archive = f"/tmp/trials/{case_id}/trial_{trial_index:03d}.tar"
    exe.execute(f"mkdir -p /tmp/trials/{case_id} 2>/dev/null")
    local_archive = local_trial.parent / f"trial_{trial_index:03d}.tar"

    try:
        # 1. 远程打包（用 * 替代 . 避免 tar 条目带 ./ 前缀，Windows 下无法解压）
        info(f"下载: 远程打包 {total_remote} 个文件")
        ec, tar_out, tar_err = exe.execute(
            f"cd {remote_trial} && tar cf {remote_archive} * 2>&1", timeout=120)
        if ec != 0:
            return json.dumps({"status": "failed", "error": f"远程打包失败: {tar_err or tar_out}"}, ensure_ascii=False)

        # 2. 获取远程包大小
        _, size_out, _ = exe.execute(f"stat -c%s {remote_archive} 2>/dev/null")
        archive_bytes = int(size_out.strip()) if size_out.strip().isdigit() else 0

        # 3. 下载单个压缩包（一次 SSH 连接），带进度回调
        info(f"下载: 传输压缩包 ({archive_bytes / 1024 / 1024:.1f}MB)")
        emit("download_start", {"trial_index": trial_index, "total_bytes": archive_bytes})

        def _dl_progress(transferred, total):
            # 限频：最多每 0.5s emit 一次，避免事件洪泛拖慢 JSONL
            _now = time.time()
            if _now - _dl_progress._last_emit < 0.5:
                return
            _dl_progress._last_emit = _now
            emit("download_progress", {
                "transferred": transferred, "total": total,
                "percent": round(transferred / total * 100, 1) if total else 0,
            })
        _dl_progress._last_emit = 0.0

        ok = exe.download_file(remote_archive, local_archive, progress_callback=_dl_progress)
        if not ok:
            emit("download_progress", {"transferred": 0, "total": 0, "percent": -1})
            return json.dumps({"status": "failed", "error": "下载压缩包失败"}, ensure_ascii=False)
        emit("download_progress", {"transferred": archive_bytes, "total": archive_bytes, "percent": 100})

        # 3. 本地解压（逐个处理成员，替换 Windows 不兼容字符）
        import tarfile, os as _os
        info("下载: 本地解压")
        with tarfile.open(local_archive, "r:") as tar:
            for _m in tar.getmembers():
                _m.name = _m.name.replace(":", "_").replace("?", "_").replace("*", "_")
                tar.extract(_m, local_trial, filter="data")

        # 4. 清理远程临时文件
        exe.execute(f"rm -f {remote_archive} 2>/dev/null")

        # 5. 列出已下载文件
        downloaded = sorted(
            str(p.relative_to(local_trial)) for p in local_trial.rglob("*") if p.is_file()
        )

        summary = {
            "status": "ok",
            "trial_dir": str(local_trial),
            "total_remote": total_remote,
            "downloaded": len(downloaded),
            "files": downloaded[:50],
        }
        result = json.dumps(summary, ensure_ascii=False)
        _TRIAL_STATE["_tool_cache"][_cache_key_dl] = result
        return result

    except Exception as e:
        return json.dumps({"status": "error", "error": f"下载过程异常: {e}"}, ensure_ascii=False)
    finally:
        # 清理本地临时压缩包
        if local_archive.exists():
            local_archive.unlink()


# ── 工具 12. 检查 WRF 作业状态 ──────────────────────────────────────

CHECK_WRF_JOB_SCHEMA = {
    "type": "object",
    "properties": {
        "trial_index": {"type": "integer", "description": "trial 编号（可选，留空则检查 wrf_run 目录）"},
        "case_id": {"type": "string", "description": "案例 ID（可选，系统自动填充）"},
    },
    "required": [],
}


@tool(name="check_wrf_job", show_result=True)
@log_tool("检查 WRF 作业状态")
def _handle_check_wrf_job(trial_index: int = 0, case_id: str = "") -> str:
    case_id = _resolve_case_id(case_id)
    """检查远程服务器上 WRF 作业的运行状态。如果作业仍在运行，自动等 5 分钟再返回结果（避免高频轮询）。"""
    try:
        exe, wrf_run = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"})

    if trial_index:
        check_dir_new = f"{wrf_run}/trials/{case_id}/trial_{trial_index:03d}" if case_id else ""
        check_dir_old = f"{wrf_run}/trial_{trial_index:03d}"
        if check_dir_new:
            ec, out, _ = exe.execute(f"test -d {check_dir_new} && echo OK || echo MISSING")
            check_dir = check_dir_new if "OK" in out else check_dir_old
        else:
            check_dir = check_dir_old
    else:
        check_dir = wrf_run

    ec, out, _ = exe.execute(f"ls {check_dir}/wrfout_d0* 2>/dev/null | wc -l")
    wrfout_count = int(out.strip()) if out.strip().isdigit() else 0

    ec, proc_out, _ = exe.execute(f"pgrep -f 'mpirun.*wrf' 2>/dev/null || echo 'not running'")
    is_running = "not running" not in proc_out

    # ── 自动等待 5 分钟（如果作业仍在运行，避免高频轮询） ──
    if is_running:
        info(f"WRF 作业正在运行（trial {trial_index}），等待 300 秒后重新检查...")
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

    return json.dumps({
        "status": status,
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


# ── 工具 13. 列出 Trial ─────────────────────────────────────────────

LIST_TRIALS_SCHEMA = {
    "type": "object",
    "properties": {
        "case_id": {"type": "string", "description": "案例 ID（可选），留空列出所有 trial"},
    },
    "required": [],
}


@tool(name="list_trials", show_result=True)
@log_tool("列出 Trial")
def _handle_list_trials(case_id: str = "") -> str:
    """列出远程服务器上所有 trial 目录及其文件统计信息。"""
    try:
        exe, wrf_run = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"})

    # 同时扫旧路径 (trial_*/) 和新路径 (trials/*/trial_*/)
    ec1, out1, _ = exe.execute(f"ls -d {wrf_run}/trial_*/ 2>/dev/null")
    ec2, out2, _ = exe.execute(f"ls -d {wrf_run}/trials/*/trial_*/ 2>/dev/null")
    dirs = [d.strip().rstrip("/") for d in (out1 + "\n" + out2).split("\n") if d.strip()]

    if not dirs:
        return json.dumps({"status": "ok", "trials": [], "total_trials": 0})

    trials = []
    for d in sorted(dirs):
        trial_name = d.split("/")[-1]
        _, fcount, _ = exe.execute(f"find {d} -type f 2>/dev/null | wc -l")
        _, size_out, _ = exe.execute(f"du -sh {d} 2>/dev/null | cut -f1")
        _, mod_out, _ = exe.execute(f"stat -c '%y' {d} 2>/dev/null | cut -d. -f1")
        _, wrf_count, _ = exe.execute(f"ls {d}/wrfout_d0* 2>/dev/null | wc -l")
        trials.append({
            "name": trial_name,
            "files": int(fcount.strip()) if fcount.strip().isdigit() else 0,
            "size": size_out.strip() or "N/A",
            "last_modified": mod_out.strip() or "N/A",
            "wrfout_files": int(wrf_count.strip()) if wrf_count.strip().isdigit() else 0,
        })

    return json.dumps({
        "status": "ok",
        "trials": trials,
        "total_trials": len(trials),
    }, ensure_ascii=False)


# ── 工具 14. 清理 Trial ─────────────────────────────────────────────

CLEANUP_TRIALS_SCHEMA = {
    "type": "object",
    "properties": {
        "case_id": {"type": "string", "description": "案例 ID"},
        "keep_last_n": {
            "type": "integer",
            "description": "保留最近的 N 个 trial，默认 5，设为 0 则全部删除",
        },
        "dry_run": {
            "type": "boolean",
            "description": "仅列出要删除的目录，不实际删除",
        },
    },
    "required": [],
}


@tool(name="cleanup_trials", show_result=True)
@log_tool("清理 Trial")
def _handle_cleanup_trials(case_id: str = "", keep_last_n: int = 5, dry_run: bool = True) -> str:
    """删除远程服务器上旧的 trial 目录释放磁盘空间。默认先 dry_run 预览。"""
    try:
        exe, wrf_run = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"})

    ec, out, _ = exe.execute(f"ls -d {wrf_run}/trial_*/ 2>/dev/null | sort")
    dirs = [d.strip().rstrip("/") for d in out.split("\n") if d.strip()]

    if not dirs:
        return json.dumps({"status": "ok", "message": "没有 trial 目录需要清理"})

    def _trial_num(d):
        parts = d.rstrip("/").split("_")
        return int(parts[-1]) if parts[-1].isdigit() else 0
    dirs.sort(key=_trial_num)

    to_delete = dirs[:-keep_last_n] if keep_last_n > 0 else dirs

    if not to_delete:
        return json.dumps({"status": "ok", "message": f"只有 {len(dirs)} 个 trial，少于 keep_last_n={keep_last_n}，无需清理"})

    result = {
        "status": "ok",
        "dry_run": dry_run,
        "total_trials": len(dirs),
        "to_delete": len(to_delete),
        "deleted_dirs": [d.split("/")[-1] for d in to_delete],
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
        result["message"] = f"已删除 {len(to_delete)} 个 trial，释放 {result['freed_space']}"
    else:
        result["message"] = f"干运行：将删除 {len(to_delete)} 个 trial，释放 {result['freed_space']}（确认请设置 dry_run=false）"

    return json.dumps(result, ensure_ascii=False)


# ── 工具 15. 快速检查 wrfout ────────────────────────────────────────

INSPECT_WRFOUT_SCHEMA = {
    "type": "object",
    "properties": {
        "file_path": {"type": "string", "description": "wrfout 文件路径（本地路径）"},
        "domain": {"type": "integer", "description": "域编号（可选，用于快速定位）"},
    },
    "required": ["file_path"],
}


@tool(name="inspect_wrfout", show_result=True)
@log_tool("检查 wrfout")
def _handle_inspect_wrfout(file_path: str, domain: int = 0) -> str:
    """快速检查本地 wrfout 文件的变量、维度、时间步等结构化信息。"""
    from pathlib import Path as _P
    p = _P(file_path)
    if not p.exists():
        return json.dumps({"status": "failed", "error": f"文件不存在: {file_path}"})

    try:
        import xarray as xr
        ds = xr.open_dataset(p)
        info = {
            "status": "ok",
            "file": p.name,
            "size_bytes": p.stat().st_size,
            "size_readable": _fmt_size(p.stat().st_size),
            "dimensions": {k: int(v) for k, v in ds.dims.items()},
            "variables": sorted(ds.data_vars.keys()),
            "coords": sorted(ds.coords.keys()),
            "time_steps": int(ds.dims.get("Time", 0)),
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
        return json.dumps({"status": "failed", "error": "需要 xarray 库"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})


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
        "trial_dir": {"type": "string", "description": "远程 trial 目录路径"},
        "remote": {"type": "boolean", "description": "是否为远程路径，默认 True"},
    },
    "required": ["trial_dir"],
}


@tool(name="diagnose_rsl_log", show_result=True)
@log_tool("诊断 rsl 日志")
def _handle_diagnose_rsl_log(trial_dir: str, remote: bool = True) -> str:
    """解析 WRF 的 rsl.error.0000 日志，自动识别崩溃原因并给出修复建议。"""
    rsl_content = ""

    if remote:
        try:
            exe, _ = _ssh_connect()
        except Exception as e:
            return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"})
        ec, out, _ = exe.execute(f"cat {trial_dir}/rsl.error.0000 2>/dev/null || echo 'FILE_NOT_FOUND'")
        rsl_content = out
    else:
        from pathlib import Path as _P
        p = _P(trial_dir) / "rsl.error.0000"
        if p.exists():
            rsl_content = p.read_text(encoding="utf-8", errors="replace")
        else:
            return json.dumps({"status": "failed", "error": f"文件不存在: {p}"})

    if not rsl_content.strip():
        return json.dumps({"status": "ok", "findings": [], "summary": "rsl.log 为空，WRF 可能尚未启动"})

    findings = []
    signatures = [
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
        "total_lines": len(all_lines),
        "cfl_count": cfl_count,
        "cfl_domains": sorted(cfl_domains) if cfl_domains else None,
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
    _handle_generate_namelist,
    _handle_validate_namelist_config,
    _handle_check_remote_env,
    _handle_download_trial,
    _handle_check_wrf_job,
    _handle_list_trials,
    _handle_cleanup_trials,
    _handle_inspect_wrfout,
    _handle_diagnose_rsl_log,
]
