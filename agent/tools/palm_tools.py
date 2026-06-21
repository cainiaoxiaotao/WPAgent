"""PALM 相关工具 — PALMPY/WRF4PALM/PALM 配置生成、执行、验证。"""

from __future__ import annotations

import json
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool, info, warn, detail as _detail

_V4_ROOT = Path(__file__).resolve().parent.parent.parent

# 工具间共享上下文（与 wrf_tools 共享 _TRIAL_STATE）
from agent.tools.wrf_tools import _TRIAL_STATE, _resolve_case_id, _project_trials_dir
from agent.tools.diagnose_palm_log import _handle_diagnose_palm_log


# ── PALM 模板引用（来自 namelist_renderer，与 wrf_tools 相同的 import 模式） ──
from app.services.namelist_renderer import (
    _FALLBACK_PALMPY,
    _FALLBACK_WRF4PALM,
    _FALLBACK_PALM,
)

# PALM 已知参数集合（用于输入验证、经验文件补全）
_KNOWN_PALM_KEYS = {
    # grid
    "palm_nx", "palm_ny", "palm_nz", "palm_dx_m", "palm_dy_m", "palm_dz_m",
    "palm_width_m", "palm_height_m", "palm_zmax",
    "dz_stretch_factor", "dz_stretch_level", "dz_max",
    "palm_fft_method", "palm_psolver",
    # runtime
    "end_time", "dt_run_control", "output_dt", "avg_dt",
    "data_output", "data_output_pr",
    "create_disturbances",
    # radiation
    "radiation_scheme", "albedo_type", "constant_albedo", "dt_radiation",
    # land surface
    "surface_type", "vegetation_type", "soil_type",
    "conserve_water_content", "roughness_length",
    "constant_roughness", "constant_flux_layer",
    # urban
    "building_type",
    # cloud microphysics
    "cloud_physics", "cloud_scheme",
    # palmpy
    "palmpy_mapdialect", "palmpy_source_landuse_field", "palmpy_source_pavement_field",
    "palmpy_module_path", "palmpy_input_dir", "palmpy_output_dir", "palmpy_tmp_dir",
    "palmpy_input_crs_epsg", "palmpy_origin_x", "palmpy_origin_y",
    "palmpy_dhm_file", "palmpy_landuse_file", "palmpy_tree_file",
    "palmpy_pavement_file", "palmpy_building_file", "palmpy_simtime_seconds",
    "palmpy_rotation_angle", "palmpy_veg_height_bot", "palmpy_set_vmag",
    "enable_terrain", "enable_landcover", "enable_pavement",
    "enable_canopy", "enable_buildings_2d", "enable_buildings_3d",
    "bulkvegclass", "bulkpavclass", "totaldomains",
    # nested domain params (domain_1_xlen, ...)
    "domain_1_xlen", "domain_1_ylen", "domain_1_xmin", "domain_1_ymin",
    "domain_1_zmax", "domain_1_xres", "domain_1_yres", "domain_1_zres",
    # wrf4palm
    "wrf4palm_geostrophic", "wrf4palm_nx", "wrf4palm_ny",
    "wrf_output_path", "wrf_output_pattern",
    "dynamic_ts_seconds", "dz_soil", "soil_moisture_default",
    "palm_z_origin", "palm_proj",
    # time/place
    "origin_time", "origin_date_time", "duration_seconds",
    "center_lat", "center_lon", "project_slug",
}

_REQUIRED_PALMPY_KEYS = {
    "palm_nx", "palm_ny",
    "palm_dx_m", "palm_dy_m",
    "end_time",
}

_REQUIRED_WRF4PALM_KEYS = {
    "palm_nx", "palm_ny", "palm_nz",
    "palm_dx_m", "palm_dy_m",
    "center_lat", "center_lon",
    "wrf_output_path",
    "origin_date_time", "end_time",
}

_REQUIRED_PALM_KEYS = {
    "palm_nx", "palm_ny", "palm_nz",
    "palm_dx_m", "palm_dy_m",
    "end_time", "origin_date_time",
    "output_dt",
}

# ── SSH 连接辅助（复用 provider_palm 的连接逻辑） ────────────────────

from app.functions.provider_palm import _connect as _ssh_connect

# ── 域节模板（用于多域拼接） ───────────────────────────────────────

_DOMAIN_TEMPLATE = """

[domain_{i}]
xlen            = {xlen}
ylen            = {ylen}
xmin            = {xmin}
ymin            = {ymin}
zmax            = {zmax}
xres            = {xres}
yres            = {yres}
zres            = {zres}

doterrain       = {doterrain}
dolandcover     = {dolandcover}
dotlmbb         = {dotlmbb}
dopavedbb       = {dopavedbb}
docropfields    = False
dolad           = {dolad}
dobuildings_2d  = {dobuildings_2d}
dobuildings_3d  = {dobuildings_3d}
dovegpars       = False
doalbedopars    = False
dostreettypes   = False
dobldgpars      = False

bulkvegclass    = {bulkvegclass}
pave_alltouched = False
bulkpavclass    = {bulkpavclass}

lai_forest      = 8
lai_breihe      = 10
lai_ebgebu      = 8
a_forest        = 1.3
b_forest        = 1.1
a_breihe        = 1.3
b_breihe        = 1.1
a_ebgebu        = 1.3
b_ebgebu        = 1.1
"""

# ── 共享辅助：从 params 构建模板变量表 ─────────────────────────────


def _build_vars_dict(params: dict) -> dict:
    """从用户传入的 params 构建完整的模板变量字典。"""
    def _ff(v, default=0):
        return f"{float(v):.1f}" if v is not None else str(default)

    def _fi(v, default=0):
        return str(int(v)) if v is not None else str(default)

    def _pybool(v):
        return "True" if v else "False"

    def _palmbool(v):
        return ".T." if v else ".F."

    _get = params.get

    return {
        # palmpy
        "project_slug": str(_get("project_slug", "palm_case")),
        "origin_time": str(_get("origin_time", "2025-01-08 00:00:00")),
        "palmpy_mapdialect": str(_get("palmpy_mapdialect", "DM01AVZH24")),
        "palmpy_source_landuse_field": str(_get("palmpy_source_landuse_field", "OBJEKTART")),
        "palmpy_source_pavement_field": str(_get("palmpy_source_pavement_field", "BELAGSART")),
        "totaldomains": _fi(_get("totaldomains"), 1),
        "veg_height_bot": _ff(_get("palmpy_veg_height_bot"), 1.0),
        "rotation_angle": _ff(_get("palmpy_rotation_angle"), 0.0),
        "set_vmag": _fi(_get("palmpy_set_vmag"), 2),
        "palmpy_simtime": _ff(_get("palmpy_simtime_seconds", _get("end_time", 10800))),
        "palmpy_module_path": str(_get("palmpy_module_path", "")),
        "palmpy_input_dir": str(_get("palmpy_input_dir", "")),
        "palmpy_output_dir": str(_get("palmpy_output_dir", "")),
        "palmpy_tmp_dir": str(_get("palmpy_tmp_dir", "")),
        "palmpy_input_crs_epsg": _fi(_get("palmpy_input_crs_epsg"), 32648),
        "palmpy_dhm_file": str(_get("palmpy_dhm_file", "")),
        "palmpy_landuse_file": str(_get("palmpy_landuse_file", "")),
        "palmpy_tree_file": str(_get("palmpy_tree_file", "")),
        "palmpy_pavement_file": str(_get("palmpy_pavement_file", "")),
        "palmpy_building_file": str(_get("palmpy_building_file", "")),
        "palm_width_m": _fi(_get("palm_width_m"), 500),
        "palm_height_m": _fi(_get("palm_height_m"), 500),
        "palmpy_origin_x": _ff(_get("palmpy_origin_x"), 0.0),
        "palmpy_origin_y": _ff(_get("palmpy_origin_y"), 0.0),
        "palm_zmax": _fi(_get("palm_zmax"), 400),
        "palm_dx_m": _fi(_get("palm_dx_m"), 10),
        "palm_dy_m": _fi(_get("palm_dy_m"), 10),
        "palm_dz_m": _ff(_get("palm_dz_m"), 10.0),
        "enable_terrain": _pybool(_get("enable_terrain", True)),
        "enable_landcover": _pybool(_get("enable_landcover", True)),
        "enable_pavement": _pybool(_get("enable_pavement", True)),
        "enable_canopy": _pybool(_get("enable_canopy", True)),
        "enable_buildings_2d": _pybool(_get("enable_buildings_2d", True)),
        "enable_buildings_3d": _pybool(_get("enable_buildings_3d", False)),
        "bulkvegclass": _fi(_get("bulkvegclass"), 3),
        "bulkpavclass": _fi(_get("bulkpavclass"), 1),
        # wrf4palm
        "wrf4palm_geostrophic": str(_get("wrf4palm_geostrophic", "p")),
        "palm_proj": str(_get("palm_proj", "")),
        "center_lat": _ff(_get("center_lat"), 30.71423),
        "center_lon": _ff(_get("center_lon"), 103.84991),
        "wrf4palm_nx": _fi(_get("wrf4palm_nx", _get("palm_nx", 49))),
        "wrf4palm_ny": _fi(_get("wrf4palm_ny", _get("palm_ny", 49))),
        "palm_nz": _fi(_get("palm_nz"), 40),
        "palm_z_origin": _ff(_get("palm_z_origin"), 0.0),
        "dz_stretch_factor": _ff(_get("dz_stretch_factor"), 1.0),
        "dz_stretch_level": _ff(_get("dz_stretch_level"), 1200.0),
        "dz_max": _ff(_get("dz_max"), 50.0),
        "wrf_output_path": str(_get("wrf_output_path", "./wrf_output/")),
        "wrf_output_pattern": str(_get("wrf_output_pattern", "wrfout*")),
        "wrf_start_year": _fi(_get("wrf_start_year"), 2025),
        "wrf_start_month": _fi(_get("wrf_start_month"), 1),
        "wrf_start_day": _fi(_get("wrf_start_day"), 8),
        "wrf_start_hour": _fi(_get("wrf_start_hour"), 0),
        "wrf_end_year": _fi(_get("wrf_end_year"), 2025),
        "wrf_end_month": _fi(_get("wrf_end_month"), 1),
        "wrf_end_day": _fi(_get("wrf_end_day"), 8),
        "wrf_end_hour": _fi(_get("wrf_end_hour"), 3),
        "dynamic_ts": _ff(_get("dynamic_ts_seconds", 1800)),
        "dz_soil": str(_get("dz_soil", "0.01, 0.02, 0.04, 0.06, 0.14, 0.26, 0.54, 1.86")),
        "soil_moisture_default": _ff(_get("soil_moisture_default"), 0.3),
        # palm p3d
        "palm_nx": _fi(_get("palm_nx"), 49),
        "palm_ny": _fi(_get("palm_ny"), 49),
        "palm_fft_method": str(_get("palm_fft_method", "fftw")),
        "roughness_length": _ff(_get("roughness_length"), 0.1),
        "origin_date_time": str(_get("origin_date_time", "2025-01-08 00:00:00 +08")),
        "duration_seconds": _fi(_get("end_time", 10800)),
        "output_dt": _ff(_get("output_dt"), 60.0),
        "avg_dt": _ff(_get("avg_dt", _get("output_dt", 60.0))),
        "data_output_pr": str(_get("data_output_pr", "'u', 'v', 'w'")),
        "data_output": str(_get("data_output",
            "u',  'u_av', 'v',  'v_av', 'w',  'w_av', 'theta', 'theta_av'")),
        "radiation_scheme": str(_get("radiation_scheme", "rrtmg")),
        "albedo_type": _fi(_get("albedo_type"), 5),
        "constant_albedo": _palmbool(_get("constant_albedo", False)),
        "surface_type": str(_get("surface_type", "read_from_file")),
        "vegetation_type": _fi(_get("vegetation_type"), 2),
        "soil_type": _fi(_get("soil_type"), 3),
        "conserve_water_content": _palmbool(_get("conserve_water_content", True)),
        "building_type": _fi(_get("building_type"), 1),
    }


def _render_template(template: str, vd: dict) -> str:
    """模板变量替换。"""
    result = template
    for var_name, var_value in vd.items():
        placeholder = "{{ " + var_name + " }}"
        result = result.replace(placeholder, str(var_value))
    return result


def _warn_unknown_params(params: dict):
    """输出未知参数警告（跳过 _ 开头和 domain_N_ 类参数）。"""
    import re as _re
    unknown = [
        k for k in params
        if k not in _KNOWN_PALM_KEYS
        and not k.startswith("_")
        and not _re.match(r"^domain_\d+_", k)
    ]
    for _uk in unknown:
        warn(f"忽略未知 PALM 参数: {_uk}")
        params.pop(_uk)


# ── 工具 1a. 生成 PALMPY 配置 ──────────────────────────────────────


GENERATE_PALMPY_CONFIG_SCHEMA = {
    "type": "object",
    "properties": {
        "config_dir": {
            "type": "string",
            "description": "配置写入目录（本地路径），palmpy.ini 将写入此目录",
        },
        "params_json": {
            "type": "string",
            "description": (
                "PALMPY 配置参数的 JSON 字符串（仅影响 palmpy.ini，不影响 WRF4PALM/PALM）。\n"
                "在设置参数前，请先查阅 knowledge/palm/palmpy_config.md 获取完整参数说明、"
                "默认值、可用值（如 mapdialect 的可选值）和典型配置示例。\n"
                "必填: palm_nx, palm_ny, palm_dx_m, palm_dy_m, end_time（模拟时长秒数）。\n"
                "常用 GIS 参数: palmpy_input_dir, palmpy_dhm_file, palmpy_landuse_file, "
                "palmpy_building_file, palmpy_tree_file, palmpy_pavement_file。\n"
                "开关参数: enable_terrain, enable_landcover, enable_buildings_2d, "
                "enable_buildings_3d, enable_canopy, enable_pavement。\n"
                "网格参数: palm_width_m, palm_height_m, palm_zmax, palm_nz, palm_dz_m。\n"
                "其他: palmpy_mapdialect, palmpy_input_crs_epsg, palmpy_origin_x, "
                "palmpy_origin_y, rotation_angle, palmpy_veg_height_bot, set_vmag, "
                "palmpy_simtime_seconds, bulkvegclass, bulkpavclass。\n"
                "嵌套域: 设置 totaldomains=N（默认 1），子域网格参数通过 domain_1_xlen, "
                "domain_1_ylen, domain_1_xmin, domain_1_ymin, domain_1_zmax, "
                "domain_1_xres, domain_1_yres, domain_1_zres 等传入。\n"
                "palmpy_input_dir 可不传，系统自动从 user_config.yaml 读取 palmpy_input_dir_remote。\n"
            ),
        },
        "case_id": {
            "type": "string",
            "description": "案例 ID（可选）",
        },
    },
    "required": ["config_dir", "params_json"],
}


@tool(name="generate_palmpy_config", show_result=True)
@log_tool("生成 PALMPY 配置")
def _handle_generate_palmpy_config(
    config_dir: str, params_json: str, case_id: str = "",
) -> str:
    """根据参数生成 palmpy.ini 配置文件。

    palmpy.ini 配置 PALMPY 预处理阶段，指定 GIS 输入文件路径、
    网格定义和各要素开关（地形/地表/建筑/植被）。
    运行 run_palmpy 之前必须先调用此工具。

    配置参数前请查阅 knowledge/palm/palmpy_config.md 获取完整参数说明、
    默认值、可用值（如 mapdialect 可选值、植被参数等）以及典型配置示例。
    """
    case_id = _resolve_case_id(case_id)
    import json as _json

    try:
        params = _json.loads(params_json)
    except _json.JSONDecodeError as e:
        return _json.dumps({"status": "failed", "error": f"params_json 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(params, dict):
        return _json.dumps({"status": "failed", "error": "params_json 必须是一个 JSON 对象"}, ensure_ascii=False)

    missing = [k for k in _REQUIRED_PALMPY_KEYS if k not in params]
    if missing:
        return _json.dumps({
            "status": "failed",
            "error": f"缺少必填 PALMPY 参数: {missing}",
            "hint": "请提供 palm_nx, palm_ny, palm_dx_m, palm_dy_m, end_time",
        }, ensure_ascii=False)

    _warn_unknown_params(params)

    out_dir = Path(config_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # 从 user_config.yaml 读取 palmpy_input_dir 默认值
    import yaml as _yaml
    _cfg_path = Path(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    try:
        _raw_cfg = _yaml.safe_load(_cfg_path.read_text(encoding="utf-8"))
        _data_cfg = _raw_cfg.get("data", {}) if _raw_cfg else {}
    except Exception:
        _data_cfg = {}
    _palmpy_input_remote = _data_cfg.get("palmpy_input_dir_remote", "")
    if _palmpy_input_remote and "palmpy_input_dir" not in params:
        params["palmpy_input_dir"] = _palmpy_input_remote

    vars_dict = _build_vars_dict(params)

    from app.services.namelist_renderer import _FALLBACK_PALMPY
    content = _render_template(_FALLBACK_PALMPY, vars_dict)

    # 多域支持：totaldomains > 1 时追加 [domain_N] 节
    _domains = int(params.get("totaldomains", 1))
    if _domains > 1:
        for i in range(1, _domains):
            _sec = _DOMAIN_TEMPLATE.format(
                i=i,
                xlen=params.get(f"domain_{i}_xlen", params.get("palm_width_m")),
                ylen=params.get(f"domain_{i}_ylen", params.get("palm_height_m")),
                xmin=params.get(f"domain_{i}_xmin", params.get("palmpy_origin_x")),
                ymin=params.get(f"domain_{i}_ymin", params.get("palmpy_origin_y")),
                zmax=params.get(f"domain_{i}_zmax", params.get("palm_zmax")),
                xres=params.get(f"domain_{i}_xres", params.get("palm_dx_m")),
                yres=params.get(f"domain_{i}_yres", params.get("palm_dy_m")),
                zres=params.get(f"domain_{i}_zres", params.get("palm_dz_m")),
                doterrain=vars_dict.get("enable_terrain", "True"),
                dolandcover=vars_dict.get("enable_landcover", "True"),
                dotlmbb=vars_dict.get("enable_landcover", "True"),
                dopavedbb=vars_dict.get("enable_pavement", "True"),
                dolad=vars_dict.get("enable_canopy", "True"),
                dobuildings_2d=vars_dict.get("enable_buildings_2d", "True"),
                dobuildings_3d=vars_dict.get("enable_buildings_3d", "False"),
                bulkvegclass=vars_dict.get("bulkvegclass", "3"),
                bulkpavclass=vars_dict.get("bulkpavclass", "1"),
            )
            content += _sec

    (out_dir / "palmpy.ini").write_text(content, encoding="utf-8")

    import re as _re
    unresolved = _re.findall(r'\{\{\s*(\w+)\s*\}\}', content)

    return _json.dumps({
        "status": "succeeded",
        "config_dir": str(out_dir),
        "file": "palmpy.ini",
        "params_used": {
            "grid": {"nx": params.get("palm_nx"), "ny": params.get("palm_ny"),
                     "dx": params.get("palm_dx_m"), "dy": params.get("palm_dy_m")},
            "terrain": params.get("enable_terrain", True),
            "landcover": params.get("enable_landcover", True),
            "buildings_2d": params.get("enable_buildings_2d", True),
            "buildings_3d": params.get("enable_buildings_3d", False),
            "canopy": params.get("enable_canopy", True),
            "pavement": params.get("enable_pavement", True),
        },
        "unresolved_placeholders": unresolved if unresolved else None,
    }, ensure_ascii=False)


# ── 工具 1b. 生成 WRF4PALM 配置 ────────────────────────────────────


GENERATE_WRF4PALM_CONFIG_SCHEMA = {
    "type": "object",
    "properties": {
        "config_dir": {
            "type": "string",
            "description": "配置写入目录（本地路径），wrf4palm.ini 将写入此目录",
        },
        "params_json": {
            "type": "string",
            "description": (
                "WRF4PALM 配置参数的 JSON 字符串（仅影响 wrf4palm.ini）。\n"
                "必填: palm_nx, palm_ny, palm_nz, palm_dx_m, palm_dy_m, "
                "center_lat, center_lon, wrf_output_path, origin_date_time, end_time。\n"
                "常用: dz_stretch_factor, dz_stretch_level, dz_max, "
                "dz_soil, soil_moisture_default, dynamic_ts_seconds, "
                "wrf_output_pattern, wrf_start_year/month/day/hour, "
                "wrf_end_year/month/day/hour, wrf4palm_geostrophic, "
                "palm_z_origin, palm_proj。\n"
            ),
        },
        "case_id": {
            "type": "string",
            "description": "案例 ID（可选）",
        },
    },
    "required": ["config_dir", "params_json"],
}


@tool(name="generate_wrf4palm_config", show_result=True)
@log_tool("生成 WRF4PALM 配置")
def _handle_generate_wrf4palm_config(
    config_dir: str, params_json: str, case_id: str = "",
) -> str:
    """根据参数生成 wrf4palm.ini 配置文件。

    wrf4palm.ini 配置 WRF4PALM 插值阶段，将 WRF 输出插值到 PALM 网格。
    运行 run_wrf4palm 之前必须先调用此工具。
    """
    case_id = _resolve_case_id(case_id)
    import json as _json

    try:
        params = _json.loads(params_json)
    except _json.JSONDecodeError as e:
        return _json.dumps({"status": "failed", "error": f"params_json 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(params, dict):
        return _json.dumps({"status": "failed", "error": "params_json 必须是一个 JSON 对象"}, ensure_ascii=False)

    missing = [k for k in _REQUIRED_WRF4PALM_KEYS if k not in params]
    if missing:
        return _json.dumps({
            "status": "failed",
            "error": f"缺少必填 WRF4PALM 参数: {missing}",
            "hint": "请提供 palm_nx, palm_ny, palm_nz, palm_dx_m, palm_dy_m, "
                    "center_lat, center_lon, wrf_output_path, origin_date_time, end_time",
        }, ensure_ascii=False)

    _warn_unknown_params(params)

    out_dir = Path(config_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    vars_dict = _build_vars_dict(params)

    from app.services.namelist_renderer import _FALLBACK_WRF4PALM
    content = _render_template(_FALLBACK_WRF4PALM, vars_dict)
    (out_dir / "wrf4palm.ini").write_text(content, encoding="utf-8")

    # 保存 config_dir 到共享上下文，供 run_wrf4palm 使用
    _TRIAL_STATE[case_id] = {
        "config_dir": str(out_dir),
        "case_id": case_id,
    }

    import re as _re
    unresolved = _re.findall(r'\{\{\s*(\w+)\s*\}\}', content)

    return _json.dumps({
        "status": "succeeded",
        "config_dir": str(out_dir),
        "file": "wrf4palm.ini",
        "unresolved_placeholders": unresolved if unresolved else None,
    }, ensure_ascii=False)


# ── 工具 1c. 生成 PALM namelist ────────────────────────────────────


GENERATE_PALM_NAMELIST_SCHEMA = {
    "type": "object",
    "properties": {
        "config_dir": {
            "type": "string",
            "description": "配置写入目录（本地路径），palm_p3d 将写入此目录",
        },
        "params_json": {
            "type": "string",
            "description": (
                "PALM 模拟器 namelist 参数的 JSON 字符串（仅影响 palm_p3d）。\n"
                "必填: palm_nx, palm_ny, palm_nz, palm_dx_m, palm_dy_m, "
                "end_time, origin_date_time, output_dt。\n"
                "常用: radiation_scheme, surface_type, vegetation_type, soil_type, "
                "roughness_length, data_output, data_output_pr, avg_dt, "
                "albedo_type, constant_albedo, building_type, "
                "cloud_physics, cloud_scheme, "
                "create_disturbances, dt_run_control。\n"
            ),
        },
        "case_id": {
            "type": "string",
            "description": "案例 ID（可选）",
        },
    },
    "required": ["config_dir", "params_json"],
}


@tool(name="generate_palm_namelist", show_result=True)
@log_tool("生成 PALM namelist")
def _handle_generate_palm_namelist(
    config_dir: str, params_json: str, case_id: str = "",
) -> str:
    """根据参数生成 palm_p3d（PALM 模拟器 namelist）。

    palm_p3d 配置 PALM 大涡模拟的运行参数（时间步、物理方案、输出变量等）。
    运行 run_palm 之前必须先调用此工具。
    """
    case_id = _resolve_case_id(case_id)
    import json as _json

    try:
        params = _json.loads(params_json)
    except _json.JSONDecodeError as e:
        return _json.dumps({"status": "failed", "error": f"params_json 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(params, dict):
        return _json.dumps({"status": "failed", "error": "params_json 必须是一个 JSON 对象"}, ensure_ascii=False)

    missing = [k for k in _REQUIRED_PALM_KEYS if k not in params]
    if missing:
        return _json.dumps({
            "status": "failed",
            "error": f"缺少必填 PALM 参数: {missing}",
            "hint": "请提供 palm_nx, palm_ny, palm_nz, palm_dx_m, palm_dy_m, "
                    "end_time, origin_date_time, output_dt",
        }, ensure_ascii=False)

    _warn_unknown_params(params)

    out_dir = Path(config_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    vars_dict = _build_vars_dict(params)

    from app.services.namelist_renderer import _FALLBACK_PALM
    content = _render_template(_FALLBACK_PALM, vars_dict)
    (out_dir / "palm_p3d").write_text(content, encoding="utf-8")

    # 保存 config_dir 到共享上下文，供 run_palm 使用
    _TRIAL_STATE[case_id] = {
        "config_dir": str(out_dir),
        "case_id": case_id,
    }

    import re as _re
    unresolved = _re.findall(r'\{\{\s*(\w+)\s*\}\}', content)

    return _json.dumps({
        "status": "succeeded",
        "config_dir": str(out_dir),
        "file": "palm_p3d",
        "params_used": {
            "grid": {"nx": params.get("palm_nx"), "ny": params.get("palm_ny"), "nz": params.get("palm_nz"),
                     "dx": params.get("palm_dx_m"), "dy": params.get("palm_dy_m"), "dz": params.get("palm_dz_m")},
            "surface": {"type": params.get("surface_type"), "veg": params.get("vegetation_type"),
                        "soil": params.get("soil_type")},
            "radiation": {"scheme": params.get("radiation_scheme"), "albedo": params.get("albedo_type")},
        },
        "unresolved_placeholders": unresolved if unresolved else None,
    }, ensure_ascii=False)


# ── 工具 2. 检查 PALM 输入数据 ──────────────────────────────────────

CHECK_PALM_ENV_SCHEMA = {
    "type": "object",
    "properties": {
        "scope": {
            "type": "string",
            "enum": ["all", "palmpy", "wrf4palm", "palm"],
            "description": "检查范围: all（全检）, palmpy（仅 PALMPY）, wrf4palm（仅 WRF4PALM）, palm（仅 PALM）",
        },
    },
    "required": [],
}


@tool(name="check_palm_env", show_result=True)
@log_tool("检查 PALM 环境")
def _handle_check_palm_env(scope: str = "all") -> str:
    """检查远程服务器上 PALMPY/WRF4PALM/PALM 环境的就绪状态。

    支持按场景（scope）选择性检查：只跑 PALMPY 时不必检查 WRF4PALM 和 PALM。
    """
    try:
        exe, env = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    checks = {}

    # PALMPY 目录（在 palmpy / wrf4palm / all 场景下检查）
    if scope in ("all", "palmpy", "wrf4palm"):
        path = env["palmpy_dir"]
        ec, out, _ = exe.execute(f"test -e {path} && echo OK || echo MISSING")
        checks["PALMPY 目录"] = {"path": path, "exists": "OK" in out}

    # WRF4PALM 目录 + 执行入口 + wrf_output（在 wrf4palm / palm / all 场景下检查）
    if scope in ("all", "wrf4palm", "palm"):
        path = env["wrf4palm_dir"]
        ec, out, _ = exe.execute(f"test -e {path} && echo OK || echo MISSING")
        checks["WRF4PALM 目录"] = {"path": path, "exists": "OK" in out}

        ec, out, _ = exe.execute(f"test -f {path}/wrf4palm_run.py && echo OK || echo MISSING")
        checks["WRF4PALM 执行入口"] = {"path": f"{path}/wrf4palm_run.py", "exists": "OK" in out}

        ec, out, _ = exe.execute(
            f"test -d {path}/wrf_output && ls {path}/wrf_output/wrfout* 2>/dev/null | wc -l || echo 0"
        )
        cnt = int(out.strip()) if out.strip().isdigit() else 0
        checks["WRF4PALM 输入数据"] = {
            "path": f"{path}/wrf_output", "wrfout_count": cnt, "ready": cnt > 0,
        }

    # PALM 运行目录 + 可执行文件 + .nc 文件（在 palm / all 场景下检查）
    if scope in ("all", "palm"):
        for key, label in [("palm_run_dir", "PALM 运行目录"), ("palm_binary", "PALM 可执行文件")]:
            p = env[key]
            ec, out, _ = exe.execute(f"test -e {p} && echo OK || echo MISSING")
            checks[label] = {"path": p, "exists": "OK" in out}

        ec, nc_count, _ = exe.execute(
            f"find {env['palm_home']} -name '*.nc' -type f 2>/dev/null | head -20"
        )
        checks["PALM 静态/动态文件"] = {
            "files_found": [f.strip() for f in nc_count.split("\n") if f.strip()] if nc_count.strip() else [],
        }

    # 磁盘空间（始终检查）
    ec, df_out, _ = exe.execute(f"df -h {env['palm_home']} 2>/dev/null | tail -1")
    df_parts = df_out.split() if df_out else []
    checks["磁盘空间"] = {
        "home": env["palm_home"],
        "usage": df_parts[4] if len(df_parts) > 4 else "N/A",
        "available": df_parts[3] if len(df_parts) > 3 else "N/A",
    }

    all_ok = all(v.get("exists", True) for v in checks.values() if "exists" in v)
    return json.dumps({
        "status": "ok" if all_ok else "degraded",
        "scope": scope,
        "all_checks_passed": all_ok,
        "checks": checks,
    }, ensure_ascii=False)


# ── 工具 3. 执行 PALM ──────────────────────────────────────────────

RUN_PALM_SCHEMA = {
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
            "description": "PALM 配置目录（含 palmpy.ini, wrf4palm.ini, palm_p3d）",
        },
    },
    "required": ["trial_index"],
}


@tool(name="run_palmpy", show_result=True)
@log_tool("运行 PALMPY 预处理")
def _handle_run_palmpy(
    case_id: str = "",
    config_dir: str = "",
) -> str:
    """在远程服务器上单独执行 PALMPY 预处理。

    PALMPY 读取 palmpy.ini，将 GIS 静态数据转为 PALM 的静态输入文件。
    此工具不执行 WRF4PALM 或 PALM 主模拟，适合先预处理再手动检查。

    前置条件: 已通过 generate_palmpy_config 生成 palmpy.ini
    输出: PALM 静态输入文件（地形、地表分类、建筑等）
    """
    case_id = _resolve_case_id(case_id)

    state = _TRIAL_STATE.get(case_id, {})
    resolved_config_dir = config_dir or state.get("config_dir", "")

    from app.functions.provider_palm import execute_palmpy

    result = execute_palmpy(case_id=case_id, config_dir=resolved_config_dir)

    if result.status == "succeeded":
        data = result.data or {}
        return json.dumps({
            "status": "succeeded",
            "message": result.message,
            "palmpy_ec": data.get("palmpy", {}).get("ec", 0),
            "palmpy_dir": data.get("palmpy_dir", ""),
        }, ensure_ascii=False)
    else:
        data = result.data or {}
        return json.dumps({
            "status": "failed",
            "error": result.message,
            "palmpy": data.get("palmpy", {}),
        }, ensure_ascii=False)


# ── 工具 4. 运行 WRF4PALM ──────────────────────────────────────────────


@tool(name="run_wrf4palm", show_result=True)
@log_tool("运行 WRF4PALM 插值")
def _handle_run_wrf4palm(
    case_id: str = "",
    config_dir: str = "",
) -> str:
    """在远程服务器上单独执行 WRF4PALM 插值。

    WRF4PALM 读取 wrf4palm.ini，将 WRF 输出（wrfout）插值到 PALM 网格上。

    前置条件: 已有 WRF 模拟结果（wrfout 文件）
    输出: PALM 初始场和边界条件
    """
    case_id = _resolve_case_id(case_id)

    state = _TRIAL_STATE.get(case_id, {})
    resolved_config_dir = config_dir or state.get("config_dir", "")

    from app.functions.provider_palm import execute_wrf4palm

    result = execute_wrf4palm(case_id=case_id, config_dir=resolved_config_dir)

    if result.status == "succeeded":
        data = result.data or {}
        return json.dumps({
            "status": "succeeded",
            "message": result.message,
            "wrf4palm_ec": data.get("wrf4palm", {}).get("ec", 0),
            "wrf4palm_dir": data.get("wrf4palm_dir", ""),
        }, ensure_ascii=False)
    else:
        data = result.data or {}
        return json.dumps({
            "status": "failed",
            "error": result.message,
            "wrf4palm": data.get("wrf4palm", {}),
        }, ensure_ascii=False)


# ── 工具 5. 运行 PALM 主模拟 ────────────────────────────────────────────


@tool(name="run_palm", show_result=True)
@log_tool("运行 PALM 模拟")
def _handle_run_palm(
    trial_index: int,
    case_id: str = "",
    config_dir: str = "",
) -> str:
    """在远程服务器上执行 PALM 主模拟（LES 大涡模拟）。

    PALM 读取 palm_p3d namelist，使用 mpirun 并行运行模拟。
    完成后将输出归档到 trial_{trial_index:03d}/ 目录。

    前置条件:
      - PALM 二进制已就绪（check_palm_env 验证通过）
      - palm_p3d namelist 已生成（generate_palm_config）
      - （可选）PALMPY 静态数据和/或 WRF4PALM 边界条件已就绪
    """
    case_id = _resolve_case_id(case_id)
    if trial_index < 1:
        return json.dumps({"status": "failed", "error": "trial_index 必须 >= 1"}, ensure_ascii=False)

    state = _TRIAL_STATE.get(case_id, {})
    resolved_config_dir = config_dir or state.get("config_dir", "")

    from app.functions.provider_palm import execute_palm

    result = execute_palm(
        case_id=case_id,
        trial_index=trial_index,
        config_dir=resolved_config_dir,
    )

    if result.status == "succeeded":
        data = result.data or {}
        palm_info = data.get("palm", {})
        return json.dumps({
            "status": "succeeded",
            "output_count": palm_info.get("output_count", 0),
            "output_files": palm_info.get("output_files", []),
            "key_vars_found": palm_info.get("key_vars_found", []),
            "trial_archive": palm_info.get("trial_archive", ""),
            "message": result.message,
        }, ensure_ascii=False)
    else:
        return json.dumps({
            "status": "failed",
            "error": result.message,
            "palm": (result.data or {}).get("palm", {}),
        }, ensure_ascii=False)


# ── 工具 4. 监控 PALM 作业 ─────────────────────────────────────────

CHECK_PALM_JOB_SCHEMA = {
    "type": "object",
    "properties": {
        "trial_index": {"type": "integer", "description": "trial 编号（可选）"},
        "case_id": {"type": "string", "description": "案例 ID（可选）"},
    },
    "required": [],
}


@tool(name="check_palm_job", show_result=True)
@log_tool("检查 PALM 作业状态")
def _handle_check_palm_job(trial_index: int = 0, case_id: str = "") -> str:
    """检查远程服务器上 PALM 作业的运行状态。

    检查 PALM 进程存活、输出文件数、RUN_CONTROL 进度。
    """
    case_id = _resolve_case_id(case_id)
    try:
        exe, env = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    check_dir = f"{env['palm_run_dir']}/trial_{trial_index:03d}" if trial_index else env['palm_run_dir']

    # 检查 NC 输出文件
    _, nc_out, _ = exe.execute(f"find {check_dir} -name '*.nc' -type f 2>/dev/null | wc -l")
    nc_count = int(nc_out.strip()) if nc_out.strip().isdigit() else 0

    # 检查进程
    _, proc_out, _ = exe.execute("pgrep -f 'mpirun.*palm' 2>/dev/null || echo 'not running'")
    is_running = "not running" not in proc_out

    # 读取 RUN_CONTROL 进度
    runctl_tail = ""
    _, rctl, _ = exe.execute(f"tail -20 {check_dir}/RUN_CONTROL 2>/dev/null || "
                              f"tail -20 {env['palm_run_dir']}/RUN_CONTROL 2>/dev/null || echo 'no runctl'")
    if rctl.strip() and "no runctl" not in rctl.lower():
        runctl_tail = rctl[-3000:]

    # 检查 PALM 标准输出
    stdout_tail = ""
    _, so, _ = exe.execute(f"tail -20 {check_dir}/palm_stdout.log 2>/dev/null || "
                            f"tail -20 {env['palm_run_dir']}/palm_stdout.log 2>/dev/null || echo 'no log'")
    if so.strip() and "no log" not in so.lower():
        stdout_tail = so[-2000:]

    crash_signatures = []
    combined_log = (runctl_tail + " " + stdout_tail).lower()
    crash_kw = ["FATAL", "ERROR", "abort", "Abort", "NaN", "NaN", "floating point",
                "segmentation fault", "STOP", "TERMINATED"]
    for kw in crash_kw:
        if kw.lower() in combined_log:
            crash_signatures.append(kw)

    if nc_count > 0:
        status = "running_with_output" if is_running else ("completed" if not crash_signatures else "crashed")
    elif is_running:
        status = "running"
    else:
        status = "completed" if nc_count > 0 else "unknown"

    hints = {
        "running": "PALM 正在运行，尚无 .nc 输出，请稍后再查",
        "running_with_output": "PALM 正在运行，部分 .nc 已产出",
        "completed": "PALM 已完成，可以下载数据进行分析",
        "crashed": "PALM 已崩溃，建议查看 RUN_CONTROL 或调用 diagnose_palm_log",
        "unknown": "无法确定 PALM 作业状态",
    }

    return json.dumps({
        "status": status,
        "output_count": nc_count,
        "process_running": is_running,
        "crash_signatures": crash_signatures if crash_signatures else None,
        "runctl_tail": runctl_tail if runctl_tail else None,
        "stdout_tail": stdout_tail if stdout_tail else None,
        "hint": hints.get(status, ""),
    }, ensure_ascii=False)


# ── 工具 5. 下载 PALM Trial ──────────────────────────────────────

DOWNLOAD_PALM_TRIAL_SCHEMA = {
    "type": "object",
    "properties": {
        "trial_index": {"type": "integer", "description": "trial 编号"},
        "case_id": {"type": "string", "description": "案例 ID（可选，系统自动填充）"},
        "local_dir": {"type": "string", "description": "本地保存目录（可选）"},
    },
    "required": ["trial_index"],
}


@tool(name="download_palm_trial", show_result=True)
@log_tool("下载 PALM Trial")
def _handle_download_palm_trial(trial_index: int, case_id: str = "", local_dir: str = "") -> str:
    """将远程服务器上的 PALM trial 目录下载到本地。使用 tar 单连接传输。"""
    case_id = _resolve_case_id(case_id)
    try:
        exe, env = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    remote_trial = f"{env['palm_run_dir']}/trial_{trial_index:03d}"
    ec, out, _ = exe.execute(f"test -d {remote_trial} && echo OK || echo MISSING")
    if "MISSING" in out:
        # 回退到运行目录直接找输出
        return json.dumps({
            "status": "failed",
            "error": f"远程 PALM trial 目录不存在: {remote_trial}",
            "hint": "尝试直接下载 palm_run_dir 下的 .nc 文件",
        }, ensure_ascii=False)

    # 统计远程文件
    ec, fcount_out, _ = exe.execute(f"find {remote_trial} -type f 2>/dev/null | wc -l")
    total_remote = int(fcount_out.strip()) if fcount_out.strip().isdigit() else 0
    if total_remote == 0:
        return json.dumps({"status": "failed", "error": "远程 PALM trial 目录为空"})

    from pathlib import Path as _Path
    if local_dir:
        local_base = _Path(local_dir)
    elif case_id:
        local_base = _project_trials_dir(case_id)
    else:
        local_base = _V4_ROOT / "data" / "projects" / "unknown" / "trials"
    local_trial = local_base / f"palm_trial_{trial_index:03d}"
    local_trial.mkdir(parents=True, exist_ok=True)

    # 缓存
    _TRIAL_STATE.setdefault("_tool_cache", {})
    _cache_key = f"download_palm_trial|{remote_trial}"
    _cached = _TRIAL_STATE["_tool_cache"].get(_cache_key)
    if _cached:
        _detail("缓存: palm trial 已下载过，跳过")
        return _cached

    remote_archive = f"/tmp/palm_trial_{trial_index:03d}.tar.gz"
    local_archive = local_trial.parent / f"palm_trial_{trial_index:03d}.tar.gz"

    try:
        info(f"下载: 远程打包 {total_remote} 个 PALM 文件")
        ec, tar_out, tar_err = exe.execute(
            f"cd {remote_trial} && tar czf {remote_archive} * 2>&1", timeout=120)
        if ec != 0:
            return json.dumps({"status": "failed", "error": f"远程打包失败: {tar_err or tar_out}"}, ensure_ascii=False)

        info("下载: 传输 PALM 压缩包")
        ok = exe.download_file(remote_archive, local_archive)
        if not ok:
            return json.dumps({"status": "failed", "error": "下载 PALM 压缩包失败"}, ensure_ascii=False)

        import tarfile
        info("下载: 本地解压 PALM")
        with tarfile.open(local_archive, "r:gz") as tar:
            for _m in tar.getmembers():
                _m.name = _m.name.replace(":", "_").replace("?", "_").replace("*", "_")
                tar.extract(_m, local_trial, filter="data")

        exe.execute(f"rm -f {remote_archive} 2>/dev/null")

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
        _TRIAL_STATE["_tool_cache"][_cache_key] = result
        return result

    except Exception as e:
        return json.dumps({"status": "error", "error": f"下载 PALM 数据异常: {e}"}, ensure_ascii=False)
    finally:
        if local_archive.exists():
            local_archive.unlink()


# ── 工具 6. 检查 PALM 输出 ──────────────────────────────────────

INSPECT_PALM_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "file_path": {"type": "string", "description": "PALM NetCDF 输出文件路径（本地路径）"},
    },
    "required": ["file_path"],
}


@tool(name="inspect_palm_output", show_result=True)
@log_tool("检查 PALM 输出")
def _handle_inspect_palm_output(file_path: str) -> str:
    """快速检查 PALM NetCDF 输出文件的变量、维度和完整性。"""
    p = Path(file_path)
    if not p.exists():
        return json.dumps({"status": "failed", "error": f"文件不存在: {file_path}"})

    try:
        import xarray as xr
        ds = xr.open_dataset(p)
        info_dict = {
            "status": "ok",
            "file": p.name,
            "size_bytes": p.stat().st_size,
            "size_readable": _fmt_size(p.stat().st_size),
            "dimensions": {k: int(v) for k, v in ds.dims.items()},
            "variables": sorted(ds.data_vars.keys()),
            "coords": sorted(ds.coords.keys()),
        }
        # 检查关键变量
        key_vars = {"u", "v", "w", "theta", "u_av", "v_av", "w_av", "theta_av"}
        found = [v for v in key_vars if v in ds.data_vars]
        missing = [v for v in key_vars if v not in ds.data_vars]
        info_dict["key_vars_found"] = found
        info_dict["key_vars_missing"] = missing if missing else None

        # 检查数据损坏
        corrupt = 0
        for v in key_vars & set(ds.data_vars):
            try:
                vals = ds[v].values
                import numpy as np
                if np.any(~np.isfinite(vals)):
                    corrupt += 1
            except Exception:
                corrupt += 1
        info_dict["corrupt_variables"] = corrupt if corrupt > 0 else None

        ds.close()
        return json.dumps(info_dict, ensure_ascii=False, default=str)

    except ImportError:
        return json.dumps({"status": "failed", "error": "需要 xarray 库"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})


# ── 工具 7. 验证 PALM 输出完整性 ─────────────────────────────────

VALIDATE_PALM_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "file_path": {"type": "string", "description": "PALM NetCDF 输出文件路径（本地路径）"},
        "expected_vars": {
            "type": "string",
            "description": "期望变量的逗号分隔列表，默认 u,v,w,theta",
        },
    },
    "required": ["file_path"],
}


@tool(name="validate_palm_output", show_result=True)
@log_tool("验证 PALM 输出完整性")
def _handle_validate_palm_output(file_path: str, expected_vars: str = "u,v,w,theta") -> str:
    """验证 PALM NetCDF 输出文件的完整性和数据质量。

    检查期望变量是否存在、是否有 NaN/Inf 损坏的时间步。
    """
    p = Path(file_path)
    if not p.exists():
        return json.dumps({
            "status": "failed",
            "metric_name": "palm_output_integrity",
            "passed": False,
            "error": f"文件不存在: {file_path}",
        }, ensure_ascii=False)

    expected = set(v.strip() for v in expected_vars.split(",") if v.strip())

    try:
        import xarray as xr
        import numpy as np
        ds = xr.open_dataset(p)

        found = set(str(v).lower().strip() for v in ds.variables)
        missing = sorted(v for v in expected if v.lower() not in found)

        corrupt = 0
        for var_name in expected:
            matched = False
            for v in ds.variables:
                vname = str(v).lower().strip()
                if vname == var_name or vname.startswith(var_name.lower()):
                    try:
                        vals = ds[v].values
                        if np.any(~np.isfinite(vals)):
                            corrupt += 1
                    except Exception:
                        corrupt += 1
                    matched = True
                    break
            if not matched:
                corrupt += 1

        ds.close()
        passed = len(missing) == 0 and corrupt == 0

        return json.dumps({
            "status": "ok" if passed else "failed",
            "metric_name": "palm_output_integrity",
            "passed": passed,
            "expected_vars": sorted(expected),
            "missing_vars": missing if missing else None,
            "corrupt_variables": corrupt,
            "source": "real",
            "thresholds": {"missing_variables": 0, "corrupt_timesteps": 0},
            "values": {
                "missing_variables": len(missing),
                "corrupt_timesteps": corrupt,
                "found_variables": sorted(found),
            },
        }, ensure_ascii=False)

    except ImportError:
        return json.dumps({"status": "failed", "error": "需要 xarray 库"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})


# ── 工具 8. PALM vs ERA5 风廓线验证 ──────────────────────────────

VALIDATE_PALM_ERA5_SCHEMA = {
    "type": "object",
    "properties": {
        "palm_file": {"type": "string", "description": "PALM NetCDF 输出文件路径（本地）"},
        "era5_file": {"type": "string", "description": "ERA5 NetCDF 文件路径（本地）"},
    },
    "required": ["palm_file", "era5_file"],
}


@tool(name="validate_palm_era5", show_result=True)
@log_tool("验证 PALM vs ERA5 风廓线")
def _handle_validate_palm_era5(palm_file: str, era5_file: str) -> str:
    """对比 PALM 模拟风廓线与 ERA5 再分析数据，计算风速 MAE 和风向 MAE。

    阈值：风速 MAE ≤ 2.0，风向 MAE ≤ 45° 为通过。
    """
    palm_path = Path(palm_file)
    era5_path = Path(era5_file)

    errors = []
    if not palm_path.exists():
        errors.append(f"PALM 文件不存在: {palm_file}")
    if not era5_path.exists():
        errors.append(f"ERA5 文件不存在: {era5_file}")
    if errors:
        return json.dumps({
            "status": "failed",
            "metric_name": "palm_era5_wind_profile",
            "passed": False,
            "errors": errors,
        }, ensure_ascii=False)

    try:
        import xarray as xr
        import numpy as np

        ds_palm = xr.open_dataset(palm_path)
        ds_era5 = xr.open_dataset(era5_path)

        # 提取 u, v
        u_p = _extract_var(ds_palm, "u")
        v_p = _extract_var(ds_palm, "v")
        u_e = _extract_var(ds_era5, "u")
        v_e = _extract_var(ds_era5, "v")

        if u_p is None or v_p is None or u_e is None or v_e is None:
            ds_palm.close()
            ds_era5.close()
            return json.dumps({
                "status": "failed",
                "metric_name": "palm_era5_wind_profile",
                "passed": False,
                "error": "无法从 PALM 或 ERA5 数据中提取 u/v 变量",
            }, ensure_ascii=False)

        # 计算风速风向
        ws_p = np.sqrt(u_p**2 + v_p**2)
        ws_e = np.sqrt(u_e**2 + v_e**2)
        wd_p = np.arctan2(v_p, u_p)
        wd_e = np.arctan2(v_e, u_e)

        # 对齐长度
        min_len = min(len(ws_p), len(ws_e))
        ws_p = ws_p[:min_len]
        ws_e = ws_e[:min_len]
        wd_p = wd_p[:min_len]
        wd_e = wd_e[:min_len]

        ws_mae = float(np.nanmean(np.abs(ws_p - ws_e)))
        wd_diff = np.abs(wd_p - wd_e)
        wd_diff = np.minimum(wd_diff, 2 * np.pi - wd_diff)
        wd_mae = float(np.rad2deg(np.nanmean(wd_diff)))

        passed = ws_mae <= 2.0 and wd_mae <= 45.0

        ds_palm.close()
        ds_era5.close()

        return json.dumps({
            "status": "ok" if passed else "failed",
            "metric_name": "palm_era5_wind_profile",
            "passed": passed,
            "source": "real",
            "thresholds": {"wind_speed_mae": 2.0, "wind_direction_mae": 45.0},
            "values": {
                "wind_speed_mae": round(ws_mae, 4),
                "wind_direction_mae": round(wd_mae, 4),
            },
            "aligned_points": min_len,
        }, ensure_ascii=False)

    except ImportError:
        return json.dumps({"status": "failed", "error": "需要 xarray / numpy 库"})
    except Exception as e:
        return json.dumps({"status": "failed", "error": str(e)})


def _extract_var(ds, name: str):
    """从 xarray Dataset 中提取变量，支持精确匹配和前缀匹配。"""
    import numpy as np
    for v in ds.variables:
        vname = str(v).lower().strip()
        if vname == name or vname.startswith(name.lower()):
            try:
                vals = ds[v].values
                if vals.ndim >= 2:
                    vals = vals.reshape(-1)
                return np.asarray(vals, dtype=float)
            except Exception:
                continue
    return None


# ── 工具 9. 下载 SRTM DEM ──────────────────────────────────────────

DOWNLOAD_DEM_SRTM_SCHEMA = {
    "type": "object",
    "properties": {
        "bbox": {
            "type": "string",
            "description": "下载范围，格式: min_lon,min_lat,max_lon,max_lat（经纬度）",
        },
        "output_dir": {
            "type": "string",
            "description": "输出目录（默认: palmpy_input_dir_local + /dem）",
        },
        "resolution": {
            "type": "string",
            "enum": ["30m", "90m"],
            "description": "分辨率: 30m (推荐, zoom 13) 或 90m (zoom 11)",
        },
    },
    "required": ["bbox"],
}


@tool(name="download_dem_srtm", show_result=True)
@log_tool("下载 SRTM DEM")
def _handle_download_dem_srtm(bbox: str, output_dir: str = "", resolution: str = "30m",
                               case_id: str = "") -> str:
    """从 AWS Terrain Tiles 下载 SRTM DEM 数据。

    自动获取研究区范围内的 SRTM 瓦片，下载后合并为单一 GeoTIFF。
    默认输出到 palmpy_input_dir_local/dem/dem.tif。
    """
    case_id = _resolve_case_id(case_id)
    if not output_dir:
        output_dir = _get_palm_prep_default_dir("local")
        if output_dir:
            output_dir = str(Path(output_dir) / "dem")
    if not output_dir:
        return json.dumps({"status": "failed", "error": "请指定 output_dir 或配置 palmpy_input_dir_local"}, ensure_ascii=False)

    from app.data_sources.registry import fetch_data
    result = fetch_data("srtm", {"bbox": bbox, "resolution": resolution}, output_dir)
    if result.status == "succeeded":
        return json.dumps({"status": "succeeded", **result.data}, ensure_ascii=False)
    return json.dumps({"status": "failed", "error": result.message}, ensure_ascii=False)


# ── 工具 10. 下载 ESRI Landuse ────────────────────────────────────

DOWNLOAD_LANDUSE_ESRI_SCHEMA = {
    "type": "object",
    "properties": {
        "bbox": {
            "type": "string",
            "description": "下载范围，格式: min_lon,min_lat,max_lon,max_lat",
        },
        "output_dir": {
            "type": "string",
            "description": "输出目录（默认: palmpy_input_dir_local + /landuse）",
        },
        "year": {
            "type": "integer",
            "description": "数据年份 (2017-2024)",
        },
    },
    "required": ["bbox"],
}


@tool(name="download_landuse_esri", show_result=True)
@log_tool("下载 ESRI 土地利用")
def _handle_download_landuse_esri(bbox: str, output_dir: str = "", year: int = 2024,
                                   case_id: str = "") -> str:
    """下载 ESRI Sentinel-2 10m 土地覆盖数据。

    从 ArcGIS ImageServer 获取指定范围和年份的土地利用分类 GeoTIFF。
    默认输出到 palmpy_input_dir_local/landuse/landuse.tif。
    """
    case_id = _resolve_case_id(case_id)
    if not output_dir:
        output_dir = _get_palm_prep_default_dir("local")
        if output_dir:
            output_dir = str(Path(output_dir) / "landuse")
    if not output_dir:
        return json.dumps({"status": "failed", "error": "请指定 output_dir 或配置 palmpy_input_dir_local"}, ensure_ascii=False)

    from app.data_sources.registry import fetch_data
    result = fetch_data("esri", {"bbox": bbox, "year": year}, output_dir)
    if result.status == "succeeded":
        return json.dumps({"status": "succeeded", **result.data}, ensure_ascii=False)
    return json.dumps({"status": "failed", "error": result.message}, ensure_ascii=False)


# ── 工具 11. 下载 OSM Buildings ──────────────────────────────────

DOWNLOAD_BUILDING_OSM_SCHEMA = {
    "type": "object",
    "properties": {
        "bbox": {
            "type": "string",
            "description": "下载范围，格式: min_lon,min_lat,max_lon,max_lat",
        },
        "output_dir": {
            "type": "string",
            "description": "输出目录（默认: palmpy_input_dir_local + /buildings）",
        },
    },
    "required": ["bbox"],
}


@tool(name="download_building_osm", show_result=True)
@log_tool("下载 OSM 建筑物")
def _handle_download_building_osm(bbox: str, output_dir: str = "", case_id: str = "") -> str:
    """从 Overpass API 下载 OSM 建筑物矢量数据。

    获取研究区范围内带 building 标签的 OSM 要素，输出为 GeoJSON。
    默认输出到 palmpy_input_dir_local/buildings/buildings.geojson。
    """
    case_id = _resolve_case_id(case_id)
    if not output_dir:
        output_dir = _get_palm_prep_default_dir("local")
        if output_dir:
            output_dir = str(Path(output_dir) / "buildings")
    if not output_dir:
        return json.dumps({"status": "failed", "error": "请指定 output_dir 或配置 palmpy_input_dir_local"}, ensure_ascii=False)

    from app.data_sources.registry import fetch_data
    result = fetch_data("osm", {"bbox": bbox}, output_dir)
    if result.status == "succeeded":
        return json.dumps({"status": "succeeded", **result.data}, ensure_ascii=False)
    return json.dumps({"status": "failed", "error": result.message}, ensure_ascii=False)


# ── 工具 12. 裁剪栅格 ─────────────────────────────────────────────

CLIP_RASTER_SCHEMA = {
    "type": "object",
    "properties": {
        "input_path": {
            "type": "string",
            "description": "输入栅格文件路径（支持 .tif/.tiff/.asc/.img）",
        },
        "output_dir": {
            "type": "string",
            "description": "裁剪结果输出目录",
        },
        "clip_bbox": {
            "type": "string",
            "description": "裁剪范围，格式: min_lon,min_lat,max_lon,max_lat",
        },
    },
    "required": ["input_path", "output_dir", "clip_bbox"],
}


@tool(name="clip_raster", show_result=True)
@log_tool("裁剪栅格")
def _handle_clip_raster(input_path: str, output_dir: str, clip_bbox: str,
                         case_id: str = "") -> str:
    """按指定范围裁剪栅格文件 (GeoTIFF/ASC/IMG)。

    常用于将 DEM 或土地利用裁剪到精确的模拟区域。
    """
    case_id = _resolve_case_id(case_id)
    from app.functions.provider_palm_prep import clip_raster as _fn
    result = _fn(input_path=input_path, output_dir=output_dir, clip_bbox=clip_bbox)
    if result.status == "succeeded":
        return json.dumps({"status": "succeeded", **result.data}, ensure_ascii=False)
    return json.dumps({"status": "failed", "error": result.message}, ensure_ascii=False)


# ── 工具 13. 矢量重投影 ──────────────────────────────────────────

REPROJECT_VECTOR_SCHEMA = {
    "type": "object",
    "properties": {
        "input_path": {
            "type": "string",
            "description": "输入矢量文件路径（支持 .geojson/.json/.shp/.gpkg）",
        },
        "output_dir": {
            "type": "string",
            "description": "输出目录",
        },
        "target_crs": {
            "type": "string",
            "description": "目标坐标系，如 EPSG:32648（默认 EPSG:4326）",
        },
    },
    "required": ["input_path", "output_dir"],
}


@tool(name="reproject_vector", show_result=True)
@log_tool("重投影矢量")
def _handle_reproject_vector(input_path: str, output_dir: str, target_crs: str = "EPSG:4326",
                              case_id: str = "") -> str:
    """对矢量文件执行坐标重投影。

    将建筑物等矢量数据从原始 CRS 转换到目标 CRS（如 PALM 模拟使用的投影）。
    """
    case_id = _resolve_case_id(case_id)
    from app.functions.provider_palm_prep import reproject_vector as _fn
    result = _fn(input_path=input_path, output_dir=output_dir, target_crs=target_crs)
    if result.status == "succeeded":
        return json.dumps({"status": "succeeded", **result.data}, ensure_ascii=False)
    return json.dumps({"status": "failed", "error": result.message}, ensure_ascii=False)


# ── 工具 14. 上传 PALM 数据到远程 ─────────────────────────────────

UPLOAD_PALM_DATA_SCHEMA = {
    "type": "object",
    "properties": {
        "local_dir": {
            "type": "string",
            "description": "本地数据目录（默认: palmpy_input_dir_local）",
        },
        "remote_dir": {
            "type": "string",
            "description": "远程目标目录（默认: palmpy_input_dir_remote）",
        },
    },
    "required": [],
}


@tool(name="upload_palm_data", show_result=True)
@log_tool("上传 PALM 数据")
def _handle_upload_palm_data(local_dir: str = "", remote_dir: str = "", case_id: str = "") -> str:
    """将 PALM 输入数据从本地上传到远程服务器。

    使用 tar.gz 单连接传输整个目录，比逐文件上传更高效。
    上传后的目录路径应在 generate_palmpy_config 的 palmpy_input_dir 参数中使用。
    """
    case_id = _resolve_case_id(case_id)
    dirs = _get_palm_prep_dirs()
    if not local_dir:
        local_dir = dirs.get("local", "")
    if not remote_dir:
        remote_dir = dirs.get("remote", "")
    if not local_dir:
        return json.dumps({"status": "failed", "error": "请指定 local_dir 或配置 palmpy_input_dir_local"}, ensure_ascii=False)
    if not remote_dir:
        return json.dumps({"status": "failed", "error": "请指定 remote_dir 或配置 palmpy_input_dir_remote"}, ensure_ascii=False)

    from app.functions.provider_palm_prep import upload_palm_data as _fn
    result = _fn(local_dir=local_dir, remote_dir=remote_dir)
    if result.status == "succeeded":
        return json.dumps({"status": "succeeded", **result.data}, ensure_ascii=False)
    return json.dumps({"status": "failed", "error": result.message}, ensure_ascii=False)


# ── 内部辅助：读取 PALM 数据准备目录配置 ──────────────────────────

def _get_palm_prep_dirs() -> dict:
    """从 user_config.yaml 读取 palmpy_input_dir_local / remote。"""
    import yaml as _y
    _p = Path(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    try:
        _cfg = _y.safe_load(_p.read_text(encoding="utf-8"))
        _dc = (_cfg or {}).get("data", {})
        return {
            "local": (_dc.get("palmpy_input_dir_local") or "").strip(),
            "remote": (_dc.get("palmpy_input_dir_remote") or "").strip(),
        }
    except Exception:
        return {"local": "", "remote": ""}


def _get_palm_prep_default_dir(which: str) -> str:
    """获取 palmpy_input_dir_local 或 remote 的默认值。"""
    return _get_palm_prep_dirs().get(which, "")


# ── 工具 15. 列出 WRF trial ──────────────────────────────────────────


LIST_WRF_TRIALS_SCHEMA = {
    "type": "object",
    "properties": {
        "case_id": {"type": "string", "description": "案例 ID（可选）"},
    },
    "required": [],
}


@tool(name="list_wrf_trials", show_result=True)
@log_tool("列出 WRF trial")
def _handle_list_wrf_trials(case_id: str = "") -> str:
    """列出当前 project 下所有可用的 WRF trial 目录及 wrfout 文件数量。

    用于在运行 WRF4PALM 之前，选择需要使用的 WRF 输出数据。
    返回所有 trial 的列表，包含索引、路径、wrfout 文件数。
    """
    case_id = _resolve_case_id(case_id)
    try:
        exe, env = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    # 从 user_config.yaml 读取 WRF trial 基础路径
    import yaml as _y
    _p = Path(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    try:
        _cfg = _y.safe_load(_p.read_text(encoding="utf-8"))
        _wrf_cfg = _cfg.get("wrf", {})
    except Exception:
        _wrf_cfg = {}
    _wrf_home = _wrf_cfg.get("home", "/home/zuofengtao/Project/20260506_WRFAuto_server")
    _wrf_run_dir = _wrf_cfg.get("wrf_run_dir", "WRF/test/em_real")
    trial_base = f"{_wrf_home}/{_wrf_run_dir}"

    ec, out, _ = exe.execute(f"ls -d {trial_base}/trial_* {trial_base}/trials/*/trial_* 2>/dev/null || echo 'NO_TRIALS'")
    if "NO_TRIALS" in out:
        return json.dumps({
            "status": "ok",
            "trial_base": trial_base,
            "trials": [],
            "total": 0,
            "hint": "没有找到 WRF trial，请先运行 WRF 模拟",
        }, ensure_ascii=False)

    trials = []
    for line in out.strip().split('\n'):
        trial_dir = line.strip()
        if not trial_dir:
            continue
        import re as _re
        m = _re.search(r'trial_(\d+)', trial_dir)
        idx = int(m.group(1)) if m else 0
        _, cnt_out, _ = exe.execute(f"ls {trial_dir}/wrfout* 2>/dev/null | wc -l")
        wrfout_count = int(cnt_out.strip()) if cnt_out.strip().isdigit() else 0
        trials.append({"trial_index": idx, "path": trial_dir, "wrfout_count": wrfout_count})

    trials.sort(key=lambda t: t["trial_index"], reverse=True)

    return json.dumps({
        "status": "ok",
        "trial_base": trial_base,
        "trials": trials,
        "total": len(trials),
        "hint": "请让用户选择 trial_index，然后调用 prepare_wrf4palm_data",
    }, ensure_ascii=False)


# ── 工具 16. 准备 WRF4PALM 输入数据 ──────────────────────────────────

PREPARE_WRF4PALM_DATA_SCHEMA = {
    "type": "object",
    "properties": {
        "trial_index": {
            "type": "integer",
            "description": "WRF trial 编号（调用 list_wrf_trials 获取可用列表）",
        },
        "case_id": {"type": "string", "description": "案例 ID（可选）"},
    },
    "required": ["trial_index"],
}


@tool(name="prepare_wrf4palm_data", show_result=True)
@log_tool("准备 WRF4PALM 输入数据")
def _handle_prepare_wrf4palm_data(trial_index: int, case_id: str = "") -> str:
    """将指定 WRF trial 的 wrfout 文件复制到 WRF4PALM 的 wrf_output/ 目录。

    前置条件：先通过 list_wrf_trials 确认可用的 trial 列表。
    调用后 generate_wrf4palm_config 的 wrf_output_path 应设为 ./wrf_output/。
    """
    case_id = _resolve_case_id(case_id)
    if trial_index < 1:
        return json.dumps({"status": "failed", "error": "trial_index 必须 >= 1"}, ensure_ascii=False)

    try:
        exe, env = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    wrf4palm_dir = env["wrf4palm_dir"]
    wrf_output_dir = f"{wrf4palm_dir}/wrf_output"
    exe.execute(f"mkdir -p {wrf_output_dir}")

    # 读取 WRF trial 路径
    import yaml as _y
    _p = Path(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    try:
        _cfg = _y.safe_load(_p.read_text(encoding="utf-8"))
        _wrf_cfg = _cfg.get("wrf", {})
    except Exception:
        _wrf_cfg = {}
    _wrf_home = _wrf_cfg.get("home", "/home/zuofengtao/Project/20260506_WRFAuto_server")
    _wrf_run_dir = _wrf_cfg.get("wrf_run_dir", "WRF/test/em_real")
    # 优先新路径 trials/{case_id}/trial_{index}，回退旧路径 trial_{index}
    trial_dir_new = f"{_wrf_home}/{_wrf_run_dir}/trials/{case_id}/trial_{trial_index:03d}" if case_id else ""
    trial_dir_old = f"{_wrf_home}/{_wrf_run_dir}/trial_{trial_index:03d}"
    if trial_dir_new:
        ec, out, _ = exe.execute(f"test -d {trial_dir_new} && echo OK || echo MISSING")
        trial_dir = trial_dir_new if "OK" in out else trial_dir_old
    else:
        trial_dir = trial_dir_old

    ec, out, _ = exe.execute(f"test -d {trial_dir} && echo OK || echo MISSING")
    if "MISSING" in out:
        return json.dumps({
            "status": "failed", "error": f"trial 目录不存在: {trial_dir}",
            "hint": "先调用 list_wrf_trials 查看可用 trial",
        }, ensure_ascii=False)

    _, cnt_out, _ = exe.execute(f"ls {trial_dir}/wrfout* 2>/dev/null | wc -l")
    wrfout_count = int(cnt_out.strip()) if cnt_out.strip().isdigit() else 0
    if wrfout_count == 0:
        return json.dumps({
            "status": "failed",
            "error": f"trial {trial_index} 无 wrfout 文件",
        }, ensure_ascii=False)

    # 复制 wrfout
    exe.execute(f"rm -f {wrf_output_dir}/wrfout* 2>/dev/null; true")
    ec, cp_out, cp_err = exe.execute(f"cp {trial_dir}/wrfout* {wrf_output_dir}/ 2>&1")
    if ec != 0:
        return json.dumps({"status": "failed", "error": f"复制失败: {cp_err or cp_out}"}, ensure_ascii=False)

    _, verify_out, _ = exe.execute(f"ls {wrf_output_dir}/wrfout* 2>/dev/null | wc -l")
    copied = int(verify_out.strip()) if verify_out.strip().isdigit() else 0

    return json.dumps({
        "status": "succeeded",
        "source": trial_dir,
        "target": wrf_output_dir,
        "files_copied": copied,
        "hint": "WRF 数据已就绪。generate_wrf4palm_config 中 wrf_output_path 应设为 ./wrf_output/",
    }, ensure_ascii=False)


# ── 格式化 ───────────────────────────────────────────────────────────

def _fmt_size(b: int) -> str:
    if b > 1073741824:
        return f"{b / 1073741824:.1f} GB"
    if b > 1048576:
        return f"{b / 1048576:.1f} MB"
    return f"{b / 1024:.1f} KB"


# ── 导出工具列表 ─────────────────────────────────────────────────────

PALM_TOOLS = [
    _handle_generate_palmpy_config,
    _handle_generate_wrf4palm_config,
    _handle_generate_palm_namelist,
    _handle_check_palm_env,
    _handle_run_palmpy,
    _handle_run_wrf4palm,
    _handle_run_palm,
    _handle_check_palm_job,
    _handle_download_palm_trial,
    _handle_inspect_palm_output,
    _handle_validate_palm_output,
    _handle_validate_palm_era5,
    _handle_download_dem_srtm,
    _handle_download_landuse_esri,
    _handle_download_building_osm,
    _handle_clip_raster,
    _handle_reproject_vector,
    _handle_upload_palm_data,
    _handle_list_wrf_trials,
    _handle_prepare_wrf4palm_data,
    # Q-Loop 诊断
    _handle_diagnose_palm_log,
]
