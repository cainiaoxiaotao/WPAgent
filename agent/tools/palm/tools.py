"""PALM 相关工具 — PALMPY/WRF4PALM/PALM 配置生成、执行、验证。"""

from __future__ import annotations

import json
import shlex
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool, info, warn, detail as _detail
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
    get_artifact,
    get_config_version,
    get_simulation_case,
    latest_config_dir,
    list_artifacts,
    list_simulation_cases,
    new_artifact_id,
    new_config_version_id,
    record_config_version_validation,
    register_artifact,
)
from app.common.state import StateManager

_V4_ROOT = Path(__file__).resolve().parents[3]

from agent.tools.wrf.tools import (
    _default_config_version_dir,
    _register_config_artifact_and_version,
)
from agent.tools.palm.diagnose_log import _handle_diagnose_palm_log


# ── PALM 模板引用（来自 namelist_renderer，与 wrf_tools 相同的 import 模式） ──
from app.services.namelist_renderer import (
    _FALLBACK_PALMPY,
    _FALLBACK_WRF4PALM,
    _FALLBACK_PALM,
)


# 返回一个 SimulationCase 下默认保存 PALM/GIS 数据产物的目录。
def _default_case_artifact_dir(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_type: str,
) -> Path:
    return (
        _V4_ROOT
        / "data"
        / "projects"
        / project_id
        / "conversations"
        / conversation_id
        / "simulation_cases"
        / simulation_case_id
        / "artifacts"
        / artifact_type
    )


# 将本地或远程数据结果登记为 Artifact，方便后续步骤引用。
def _register_palm_data_artifact(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    *,
    name: str,
    artifact_type: str,
    locations: list[dict],
    source_tool: str,
    source: dict | None = None,
    metadata: dict | None = None,
) -> str:
    artifact = register_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        name=name,
        artifact_type=artifact_type,
        workflow_step_id=workflow_step_id,
        locations=locations,
        lifecycle_status="available",
        source={"tool": source_tool, **(source or {})},
        metadata=metadata or {},
    )
    return artifact.artifact_id


# Resolve and validate remote files represented by input Artifact IDs.
def _remote_artifact_inputs(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_ids: list[str] | None,
    *,
    required_types: set[str],
) -> tuple[list[str], list[str], dict[str, list[str]]]:
    """Return remote locations, missing types, and locations grouped by type."""
    remote_paths: list[str] = []
    remote_paths_by_type: dict[str, list[str]] = {}
    found_types: set[str] = set()
    for artifact_id in dict.fromkeys(artifact_ids or []):
        artifact = get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if artifact is None:
            raise ValueError(f"input Artifact 不存在: {artifact_id}")
        if artifact.lifecycle_status not in {"available", "verified"}:
            raise ValueError(
                f"input Artifact {artifact_id} 状态不可用: "
                f"{artifact.lifecycle_status}"
            )
        if artifact.artifact_type in required_types:
            found_types.add(artifact.artifact_type)
        artifact_remote_files = [
            str(location.get("path") or "").strip()
            for location in artifact.locations
            if location.get("kind") == "remote_file"
            and str(location.get("path") or "").strip()
        ]
        if (
            artifact.artifact_type in {
                "palm_static_driver",
                "palm_dynamic_driver",
            }
            and not artifact_remote_files
        ):
            raise ValueError(
                f"Artifact {artifact_id} ({artifact.artifact_type}) 必须登记远程文件，"
                "不能只登记远程目录。请先重新生成对应驱动产物。"
            )
        selected_locations = (
            artifact_remote_files
            if artifact_remote_files
            else [
                str(location.get("path") or "").strip()
                for location in artifact.locations
                if location.get("kind") == "remote_directory"
                and str(location.get("path") or "").strip()
            ]
        )
        remote_paths.extend(selected_locations)
        if artifact.artifact_type in required_types:
            remote_paths_by_type.setdefault(artifact.artifact_type, []).extend(
                selected_locations
            )
    return (
        list(dict.fromkeys(remote_paths)),
        sorted(required_types - found_types),
        {
            artifact_type: list(dict.fromkeys(paths))
            for artifact_type, paths in remote_paths_by_type.items()
        },
    )


# 从输入 Artifact 中取出 WRF4PALM 准备阶段记录的元数据。
def _wrf4palm_input_metadata(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    artifact_ids: list[str] | None,
) -> dict:
    """Return metadata from the first wrf4palm_input Artifact."""
    for artifact_id in dict.fromkeys(artifact_ids or []):
        artifact = get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if artifact and artifact.artifact_type == "wrf4palm_input":
            return dict(artifact.metadata or {})
    return {}


# Make the WRF4PALM runtime snapshot consume its SoftwareRun-local wrfout folder.
def _bind_wrf4palm_runtime_input(
    config_dir: str,
    *,
    recommended_palm_z_origin: float | None = None,
) -> dict:
    """Rewrite only the per-run config snapshot, never the ConfigVersion."""
    import re

    config_path = Path(config_dir) / "wrf4palm.ini"
    content = config_path.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'(?mi)^(\s*wrf_path\s*=\s*).*$',
        r'\1"./wrf_output/",',
        content,
        count=1,
    )
    if count != 1:
        raise ValueError("wrf4palm.ini 缺少唯一的 wrf_path 配置项")
    applied_z_origin = None
    if recommended_palm_z_origin is not None and recommended_palm_z_origin > 0:
        z_match = re.search(
            r'(?mi)^(\s*z_origin\s*=\s*)([-+]?\d+(?:\.\d+)?)(\s*,.*)$',
            updated,
        )
        if z_match and abs(float(z_match.group(2))) < 1e-6:
            applied_z_origin = float(recommended_palm_z_origin)
            updated = re.sub(
                r'(?mi)^(\s*z_origin\s*=\s*)[-+]?\d+(?:\.\d+)?(\s*,.*)$',
                rf'\g<1>{applied_z_origin:.3f}\g<2>',
                updated,
                count=1,
            )
    config_path.write_text(updated, encoding="utf-8")
    return {"applied_palm_z_origin": applied_z_origin}


# 估算 WRF4PALM 的高度基准，避免 dynamic driver 被全部插值到地形以下。
def _estimate_remote_wrf4palm_z_origin(exe, wrf_output_dir: str) -> float | None:
    """Estimate PALM z_origin from the mean HGT of the first prepared wrfout."""
    ec, file_out, _ = exe.execute(
        f"find {shlex.quote(wrf_output_dir)} -maxdepth 1 -type f "
        "-name 'wrfout_d??_*' | sort | head -1"
    )
    first_file = (file_out or "").strip().splitlines()[0] if file_out.strip() else ""
    if ec != 0 or not first_file:
        return None
    script = r"""
import sys
import xarray as xr
import numpy as np

path = sys.argv[1]
ds = xr.open_dataset(path)
hgt = ds["HGT"]
if "Time" in hgt.dims:
    hgt = hgt.isel(Time=0)
value = float(np.nanmean(hgt.values))
print(f"{value:.3f}")
"""
    cmd = (
        f"python3 - {shlex.quote(first_file)} <<'PY'\n"
        f"{script}\n"
        "PY"
    )
    ec, out, _ = exe.execute(cmd)
    if ec != 0:
        return None
    try:
        return float((out or "").strip().splitlines()[-1])
    except (ValueError, IndexError):
        return None

# PALM 已知参数集合（用于输入验证、经验文件补全）
_KNOWN_PALM_KEYS = {
    # grid
    "palm_nx", "palm_ny", "palm_nz", "palm_dx_m", "palm_dy_m", "palm_dz_m",
    "palm_width_m", "palm_height_m", "palm_zmax",
    "dz_stretch_factor", "dz_stretch_level", "dz_max",
    "palm_fft_method", "palm_psolver", "psolver",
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
    "palmpy_dhm_local_path", "palmpy_landuse_local_path",
    "palmpy_building_local_path",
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

_PALM_REJECTED_NAMELIST_KEYS = {
    "do3d_at_begin": "当前远程 PALM 25.10 会在 parin 阶段拒绝 do3d_at_begin",
    "do2d_at_begin": "当前远程 PALM 25.10 会在 parin 阶段拒绝 do2d_at_begin",
}

_PALM_STRING_ARRAY_KEYS = {
    "data_output",
    "data_output_pr",
}

_PALM_NAMELIST_PROFILE = {
    "target": "PALM 25.10",
    "source": "WPAgent fallback PALM template",
    "remote_rejected_keys": sorted(_PALM_REJECTED_NAMELIST_KEYS),
    "string_array_keys": sorted(_PALM_STRING_ARRAY_KEYS),
}

_REQUIRED_PALMPY_KEYS = {
    "palm_nx", "palm_ny",
    "palm_dx_m", "palm_dy_m",
    "center_lat", "center_lon",
    "end_time",
}

_PALMPY_CONFIG_KEYS = {
    "project_slug",
    "origin_time",
    "palm_nx",
    "palm_ny",
    "palm_dx_m",
    "palm_dy_m",
    "palm_dz_m",
    "palm_zmax",
    "center_lat",
    "center_lon",
    "end_time",
    "palmpy_mapdialect",
    "palmpy_source_landuse_field",
    "palmpy_source_pavement_field",
    "palmpy_module_path",
    "palmpy_input_dir",
    "palmpy_output_dir",
    "palmpy_tmp_dir",
    "palmpy_dhm_file",
    "palmpy_landuse_file",
    "palmpy_tree_file",
    "palmpy_pavement_file",
    "palmpy_building_file",
    "palmpy_dhm_local_path",
    "palmpy_landuse_local_path",
    "palmpy_building_local_path",
    "palmpy_rotation_angle",
    "palmpy_veg_height_bot",
    "palmpy_set_vmag",
    "palmpy_simtime_seconds",
    "enable_terrain",
    "enable_landcover",
    "enable_pavement",
    "enable_canopy",
    "enable_buildings_2d",
    "enable_buildings_3d",
    "bulkvegclass",
    "bulkpavclass",
    "totaldomains",
}

_REQUIRED_WRF4PALM_KEYS = {
    "palm_nx", "palm_ny", "palm_nz",
    "palm_dx_m", "palm_dy_m",
    "center_lat", "center_lon",
    "origin_date_time", "end_time",
    "dynamic_ts_seconds",
}

_WRF4PALM_CONFIG_KEYS = {
    *_REQUIRED_WRF4PALM_KEYS,
    "palm_dz_m",
    "palm_zmax",
    "dz_stretch_factor",
    "dz_stretch_level",
    "dz_max",
    "dz_soil",
    "soil_moisture_default",
    "wrf_output_pattern",
    "wrf4palm_geostrophic",
    "palm_z_origin",
    "palm_proj",
    "wrf4palm_nx",
    "wrf4palm_ny",
}

_WRF4PALM_PARAM_ALIASES = {
    "geostrophic": "wrf4palm_geostrophic",
    "msoil": "soil_moisture_default",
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

    def _coord(v, default=0):
        if v is None:
            return str(default)
        text = f"{float(v):.6f}".rstrip("0").rstrip(".")
        return text or "0"

    def _fi(v, default=0):
        return str(int(v)) if v is not None else str(default)

    def _pybool(v):
        return "True" if v else "False"

    def _palmbool(v):
        return ".T." if v else ".F."

    def _palm_string_list(value, default):
        """把 Python 列表或逗号分隔字符串转成 PALM 字符串数组。"""
        raw = default if value is None else value
        if isinstance(raw, (list, tuple)):
            items = [str(item).strip() for item in raw]
        else:
            items = [
                item.strip().strip("'\"")
                for item in str(raw).split(",")
            ]
        return ", ".join(f"'{item}'" for item in items if item)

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
        "palmpy_origin_x": _coord(_get("palmpy_origin_x"), 0.0),
        "palmpy_origin_y": _coord(_get("palmpy_origin_y"), 0.0),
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
        "center_lat": _coord(_get("center_lat"), 30.71423),
        "center_lon": _coord(_get("center_lon"), 103.84991),
        "wrf4palm_nx": _fi(
            _get("wrf4palm_nx", int(_get("palm_nx", 49)) + 1)
        ),
        "wrf4palm_ny": _fi(
            _get("wrf4palm_ny", int(_get("palm_ny", 49)) + 1)
        ),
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
        "palm_psolver": str(_get("palm_psolver", _get("psolver", "multigrid"))),
        "roughness_length": _ff(_get("roughness_length"), 0.1),
        "origin_date_time": str(_get("origin_date_time", "2025-01-08 00:00:00 +08")),
        "duration_seconds": _fi(_get("end_time", 10800)),
        "create_disturbances": _palmbool(
            _get("create_disturbances", True)
        ),
        "dt_run_control": _ff(_get("dt_run_control"), 60.0),
        "output_dt": _ff(_get("output_dt"), 60.0),
        "avg_dt": _ff(_get("avg_dt", _get("output_dt", 60.0))),
        "data_output_pr": _palm_string_list(_get("data_output_pr"), ["u", "v", "w"]),
        "data_output": _palm_string_list(_get(
            "data_output",
        ), ["u", "u_av", "v", "v_av", "w", "w_av", "theta", "theta_av"]),
        "radiation_scheme": str(_get("radiation_scheme", "rrtmg")),
        "albedo_type": _fi(_get("albedo_type"), 5),
        "constant_albedo": _palmbool(_get("constant_albedo", False)),
        "dt_radiation": _ff(_get("dt_radiation"), 60.0),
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


def _find_rejected_palm_keys(path: Path) -> list[str]:
    """在 namelist 文本中找出当前远程 PALM 会拒绝的参数。"""
    import re as _re

    text = path.read_text(encoding="utf-8", errors="replace")
    errors: list[str] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        body = line.split("!", 1)[0]
        match = _re.match(r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=", body)
        if not match:
            continue
        key = match.group(1).lower()
        if key in _PALM_REJECTED_NAMELIST_KEYS:
            errors.append(
                f"PALM namelist 第 {line_number} 行包含不可用参数 {key}: "
                f"{_PALM_REJECTED_NAMELIST_KEYS[key]}"
            )
    return errors


def _find_palm_string_array_errors(path: Path) -> list[str]:
    """检查 PALM 字符串数组参数是否使用了显式引号。"""
    import re as _re

    text = path.read_text(encoding="utf-8", errors="replace")
    errors: list[str] = []
    for line_number, line in enumerate(text.splitlines(), start=1):
        body = line.split("!", 1)[0]
        match = _re.match(
            r"\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*,?\s*$",
            body,
        )
        if not match:
            continue
        key = match.group(1).lower()
        if key not in _PALM_STRING_ARRAY_KEYS:
            continue
        raw_value = match.group(2).strip()
        if not raw_value:
            continue
        has_alpha = bool(_re.search(r"[A-Za-z]", raw_value))
        has_quote = "'" in raw_value or '"' in raw_value
        if has_alpha and not has_quote:
            errors.append(
                f"PALM namelist 第 {line_number} 行 {key} 的字符串数组缺少引号: "
                f"{raw_value!r}。应写成类似 'u', 'v', 'w'"
            )
            continue
        tokens = [
            item.strip()
            for item in raw_value.split(",")
            if item.strip()
        ]
        bad_tokens = [
            token
            for token in tokens
            if _re.search(r"[A-Za-z]", token)
            and not (
                (token.startswith("'") and token.endswith("'"))
                or (token.startswith('"') and token.endswith('"'))
            )
        ]
        if bad_tokens:
            errors.append(
                f"PALM namelist 第 {line_number} 行 {key} 存在未加引号的输出变量: "
                + ", ".join(bad_tokens)
            )
    return errors


def _unknown_palmpy_params(params: dict) -> list[str]:
    """返回 PALMPY 配置工具不接受的字段，避免静默忽略错误参数。"""
    import re as _re

    return sorted(
        key
        for key in params
        if (
            not key.startswith("_")
            and key not in _PALMPY_CONFIG_KEYS
            and not _re.match(r"^domain_\d+_", key)
        )
    )


def _normalize_wrf4palm_params(params: dict) -> tuple[dict, dict[str, str], list[str]]:
    """规整 WRF4PALM 工具入参，避免把 ini 字段名当作工具字段导致崩溃。"""
    normalized = dict(params)
    applied_aliases: dict[str, str] = {}
    for alias, canonical in _WRF4PALM_PARAM_ALIASES.items():
        if alias not in normalized:
            continue
        if canonical not in normalized or normalized.get(canonical) in (None, ""):
            normalized[canonical] = normalized[alias]
        normalized.pop(alias, None)
        applied_aliases[alias] = canonical

    unknown = sorted(
        key
        for key in normalized
        if not key.startswith("_") and key not in _WRF4PALM_CONFIG_KEYS
    )
    return normalized, applied_aliases, unknown


def _derive_wrf4palm_vertical(params: dict, warnings: list[str]) -> dict:
    """根据 palm_dz_m / palm_zmax / palm_nz 推导一致的垂直网格。

    WRF4PALM 的 [domain] dz 由 palm_dz_m 决定；palm_zmax 给出目标域顶后，
    工具自动推导 palm_nz（均匀网格，域顶 = nz × dz），保证与 PALMPY static
    driver 的 zmax 和 PALM namelist 的 nz/dz 可对齐。不传时保持默认行为。
    """
    result = dict(params)
    dz_raw = result.get("palm_dz_m")
    zmax_raw = result.get("palm_zmax")
    nz_raw = result.get("palm_nz")
    try:
        dz = float(dz_raw) if dz_raw not in (None, "") else None
        zmax = float(zmax_raw) if zmax_raw not in (None, "") else None
        nz = int(nz_raw) if nz_raw not in (None, "") else None
    except (TypeError, ValueError) as exc:
        raise ValueError(f"垂直网格参数无效: {exc}")
    if dz is not None and dz <= 0:
        raise ValueError("palm_dz_m 必须大于 0")
    if zmax is not None and zmax <= 0:
        raise ValueError("palm_zmax 必须大于 0")
    if zmax is None:
        return result
    effective_dz = dz if dz is not None else 10.0
    needed = max(1, int(round(zmax / effective_dz)))
    if nz is None:
        result["palm_nz"] = needed
        warnings.append(
            f"按 palm_zmax={zmax:g}、palm_dz_m={effective_dz:g} 自动推导 palm_nz={needed}"
        )
    else:
        top = nz * effective_dz
        if top < zmax:
            new_nz = max(needed, nz)
            warnings.append(
                f"palm_nz={nz}×palm_dz_m={effective_dz:g}=域顶{top:g}m 低于 "
                f"palm_zmax={zmax:g}，已将 palm_nz 调至 {new_nz}"
            )
            result["palm_nz"] = new_nz
    return result


def _validate_wrf4palm_config_file(path: Path) -> list[str]:
    """校验 WRF4PALM INI 的结构和正数参数。"""
    import ast
    import configparser

    errors: list[str] = []
    parser = configparser.RawConfigParser()
    try:
        parser.read(path, encoding="utf-8")
    except configparser.Error as exc:
        return [f"WRF4PALM 配置无法解析: {exc}"]

    required = {
        "case": ("case_name", "max_pool", "geostrophic"),
        "domain": (
            "palm_proj", "centlat", "centlon",
            "nx", "ny", "nz", "dx", "dy", "dz",
        ),
        "stretch": ("dz_stretch_factor", "dz_stretch_level", "dz_max"),
        "wrf": (
            "wrf_path", "wrf_output",
            "start_year", "start_month", "start_day", "start_hour",
            "end_year", "end_month", "end_day", "end_hour",
            "dynamic_ts",
        ),
        "soil": ("dz_soil", "msoil"),
    }
    for section, names in required.items():
        if not parser.has_section(section):
            errors.append(f"WRF4PALM 配置缺少 [{section}]")
            continue
        for name in names:
            if not parser.has_option(section, name):
                errors.append(f"WRF4PALM 配置缺少 [{section}] {name}")

    for section, name in (
        ("domain", "nx"),
        ("domain", "ny"),
        ("domain", "nz"),
        ("domain", "dx"),
        ("domain", "dy"),
        ("domain", "dz"),
        ("wrf", "dynamic_ts"),
    ):
        if not parser.has_option(section, name):
            continue
        try:
            value = ast.literal_eval(parser.get(section, name))[0]
            if float(value) <= 0:
                raise ValueError
        except (ValueError, SyntaxError, TypeError, IndexError):
            errors.append(
                f"WRF4PALM 配置 [{section}] {name} 必须为正数列表"
            )
    return errors


def _validate_palm_namelist_file(path: Path) -> list[str]:
    """校验 PALM namelist 语法和最低可运行契约。"""
    from app.functions.provider_palm import _read_palm_namelist_contract

    preflight_errors = [
        *_find_rejected_palm_keys(path),
        *_find_palm_string_array_errors(path),
    ]
    try:
        contract = _read_palm_namelist_contract(path)
    except ValueError as exc:
        return [*preflight_errors, str(exc)]
    positive_numeric_fields = {"nx", "ny", "nz", "dx", "dy", "dz", "end_time"}
    numeric_errors = [
        f"PALM namelist 参数 {name} 必须大于 0"
        for name, value in contract.items()
        if name in positive_numeric_fields and float(value) <= 0
    ]
    return [*preflight_errors, *numeric_errors]


def _normalize_palmpy_input_contract(params: dict) -> tuple[dict, list[str]]:
    """补齐 GIS 文件名并检查已启用要素都具有真实本地输入。"""
    normalized = dict(params)
    local_fields = {
        "terrain": (
            ("enable_terrain",),
            "palmpy_dhm_local_path",
            "palmpy_dhm_file",
        ),
        "landuse": (
            ("enable_landcover",),
            "palmpy_landuse_local_path",
            "palmpy_landuse_file",
        ),
        "buildings": (
            ("enable_buildings_2d", "enable_buildings_3d"),
            "palmpy_building_local_path",
            "palmpy_building_file",
        ),
    }
    normalized.setdefault(
        "enable_terrain",
        bool(str(normalized.get("palmpy_dhm_local_path") or "").strip()),
    )
    normalized.setdefault(
        "enable_landcover",
        bool(str(normalized.get("palmpy_landuse_local_path") or "").strip()),
    )
    normalized.setdefault(
        "enable_buildings_2d",
        bool(str(normalized.get("palmpy_building_local_path") or "").strip()),
    )
    normalized.setdefault("enable_buildings_3d", False)
    normalized.setdefault("enable_canopy", False)
    normalized.setdefault("enable_pavement", False)

    errors: list[str] = []
    default_names = {
        "terrain": "terrain.tif",
        "landuse": "landuse.tif",
        "buildings": "buildings.shp",
    }
    for input_name, (flag_fields, local_field, remote_field) in local_fields.items():
        enabled = any(bool(normalized.get(field)) for field in flag_fields)
        if not enabled:
            continue
        raw_path = str(normalized.get(local_field) or "").strip()
        if not raw_path:
            errors.append(f"启用 {input_name} 时必须提供 {local_field}")
            continue
        local_path = Path(raw_path).expanduser()
        if not local_path.is_file() or local_path.stat().st_size == 0:
            errors.append(f"{local_field} 文件不存在或为空: {local_path}")
            continue
        if input_name == "buildings":
            if local_path.suffix.lower() != ".shp":
                errors.append(
                    "PALMPY 建筑输入必须使用 shapefile 主文件 .shp；"
                    "不要把 .geojson 作为 gebaeudefoots。"
                )
                continue
            missing_sidecars = [
                str(local_path.with_suffix(suffix))
                for suffix in (".dbf", ".shx", ".prj")
                if not local_path.with_suffix(suffix).is_file()
            ]
            if missing_sidecars:
                errors.append(
                    "PALMPY 建筑 shapefile 缺少配套文件: "
                    + ", ".join(missing_sidecars)
                )
                continue
        normalized[local_field] = str(local_path.resolve())
        if not str(normalized.get(remote_field) or "").strip():
            normalized[remote_field] = default_names[input_name]
        if input_name == "buildings":
            remote_name = str(normalized.get(remote_field) or "").strip()
            if Path(remote_name.replace("\\", "/")).suffix.lower() != ".shp":
                errors.append(
                    f"PALMPY 建筑远程文件名必须保留 .shp 后缀，当前为: {remote_name}"
                )

    configured_names = [
        str(normalized.get(remote_field) or "").strip().replace("\\", "/")
        for _, (_, _, remote_field) in local_fields.items()
        if str(normalized.get(remote_field) or "").strip()
    ]
    duplicate_names = sorted({
        name for name in configured_names if configured_names.count(name) > 1
    })
    if duplicate_names:
        errors.append(
            "不同 GIS 角色不能使用相同的远程文件名: "
            + ", ".join(duplicate_names)
        )

    return normalized, errors


# ── 工具 1a. 生成 PALMPY 配置 ──────────────────────────────────────


GENERATE_PALMPY_CONFIG_SCHEMA = {
    "type": "object",
    "properties": {
        "params_json": {
            "type": "string",
            "description": (
                "PALMPY 工具参数的 JSON 字符串。这里只能使用工具参数名，不能复制 "
                "palmpy.ini 中的 casename、mapdialect、xlen、xmin、dhm、bb 等节内字段名。"
                "未知字段会使本次调用直接失败，不会被忽略。\n"
                "必填：palm_nx、palm_ny、palm_dx_m、palm_dy_m、center_lat、"
                "center_lon、end_time；end_time 是模拟时长秒数，不是日期字符串。\n"
                "网格点数（nx+1、ny+1）应优先选择可分解的数（如 100、120、240），"
                "避免质数点数（如 101、103）导致多核并行只能单核；"
                "例如 100×100 点应写 palm_nx=99、palm_ny=99。\n"
                "GIS 本地路径：palmpy_dhm_local_path、palmpy_landuse_local_path、"
                "palmpy_building_local_path。启用对应 terrain、landcover 或 buildings "
                "时必须提供；远程文件名默认使用 terrain.tif、landuse.tif、"
                "buildings.shp，避免不同来源的同名文件互相覆盖。PALMPY 建筑输入"
                "必须使用 shapefile 主文件 .shp，并保留 .dbf/.shx/.prj 配套文件。\n"
                "可选：project_slug、origin_time、palm_zmax、palm_dz_m、"
                "palmpy_mapdialect、palmpy_input_dir、palmpy_dhm_file、"
                "palmpy_landuse_file、palmpy_building_file、enable_terrain、"
                "enable_landcover、enable_buildings_2d、enable_buildings_3d、"
                "enable_canopy、enable_pavement、palmpy_rotation_angle、"
                "palmpy_veg_height_bot、palmpy_set_vmag、bulkvegclass、bulkpavclass。\n"
                "不要传 palmpy_input_crs_epsg、palmpy_origin_x/y、palm_width_m 或 "
                "palm_height_m，系统会根据中心点和网格自动推导。\n"
                "示例：{\"project_slug\":\"chengdu_palm\",\"palm_nx\":79,"
                "\"palm_ny\":79,\"palm_dx_m\":50,\"palm_dy_m\":50,"
                "\"center_lat\":30.54,\"center_lon\":104.31,\"end_time\":10800,"
                "\"palmpy_dhm_local_path\":\"D:/.../dem.tif\","
                "\"palmpy_landuse_local_path\":\"D:/.../landuse.tif\","
                "\"palmpy_building_local_path\":\"D:/.../buildings.shp\"}"
            ),
        },
        "parent_config_version_id": {
            "type": "string",
            "description": "修正旧配置时填写被替代的 ConfigVersion ID；首次创建时留空。",
        },
    },
    "required": ["params_json"],
}


@tool(name="generate_palmpy_config", show_result=True)
@log_tool("生成 PALMPY 配置")
def _handle_generate_palmpy_config(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    params_json: str,
    parent_config_version_id: str = "",
) -> str:
    """根据参数生成 palmpy.ini 配置文件。

    palmpy.ini 配置 PALMPY 预处理阶段，指定 GIS 输入文件路径、
    网格定义和各要素开关（地形/地表/建筑/植被）。
    运行 run_palmpy 之前必须先调用此工具。

    配置参数前请查阅 knowledge/palm/palmpy_config.md 获取完整参数说明、
    默认值、可用值（如 mapdialect 可选值、植被参数等）以及典型配置示例。
    """
    # info("[tool calling]: generate_palmpy_config")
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
            "hint": (
                "请提供 palm_nx, palm_ny, palm_dx_m, palm_dy_m, "
                "center_lat, center_lon, end_time"
            ),
        }, ensure_ascii=False)

    unknown = _unknown_palmpy_params(params)
    if unknown:
        return _json.dumps({
            "status": "failed",
            "error": f"PALMPY 工具参数包含未知字段: {unknown}",
            "hint": (
                "不要复制 palmpy.ini 的节内字段名。请使用工具 Schema 中列出的 "
                "project_slug、palmpy_*、palm_* 和 enable_* 参数名。"
            ),
            "unknown_fields": unknown,
            "accepted_fields": sorted(_PALMPY_CONFIG_KEYS),
        }, ensure_ascii=False)

    try:
        duration_seconds = float(params["end_time"])
    except (TypeError, ValueError):
        return _json.dumps({
            "status": "failed",
            "error": "end_time 必须是大于 0 的模拟时长秒数，不能使用日期时间字符串。",
        }, ensure_ascii=False)
    if duration_seconds <= 0:
        return _json.dumps({
            "status": "failed",
            "error": "end_time 必须是大于 0 的模拟时长秒数。",
        }, ensure_ascii=False)
    params["end_time"] = duration_seconds
    params, input_errors = _normalize_palmpy_input_contract(params)
    if input_errors:
        return _json.dumps({
            "status": "failed",
            "error": "PALMPY GIS 输入契约不完整。",
            "errors": input_errors,
            "hint": (
                "先用本地 GIS 工具生成处理后的文件，再把返回的本地绝对路径传给 "
                "generate_palmpy_config。"
            ),
        }, ensure_ascii=False)

    from app.functions.provider_palm_prep import (
        clip_raster as _align_raster_to_grid,
        project_lonlat,
        utm_epsg_for_lonlat,
    )

    center_lon = float(params["center_lon"])
    center_lat = float(params["center_lat"])
    target_epsg = utm_epsg_for_lonlat(center_lon, center_lat)
    requested_epsg = params.get("palmpy_input_crs_epsg")
    if requested_epsg not in (None, "") and int(requested_epsg) != target_epsg:
        return _json.dumps({
            "status": "failed",
            "error": (
                f"palmpy_input_crs_epsg={requested_epsg} 与中心点自动选择的 "
                f"EPSG:{target_epsg} 不一致"
            ),
            "hint": "不要手工估算 UTM 分区；省略该参数即可自动设置。",
        }, ensure_ascii=False)
    params["palmpy_input_crs_epsg"] = target_epsg

    expected_width = (int(params["palm_nx"]) + 1) * float(params["palm_dx_m"])
    expected_height = (int(params["palm_ny"]) + 1) * float(params["palm_dy_m"])
    for field_name, expected_value in (
        ("palm_width_m", expected_width),
        ("palm_height_m", expected_height),
    ):
        supplied = params.get(field_name)
        if supplied not in (None, "") and abs(float(supplied) - expected_value) > 0.01:
            return _json.dumps({
                "status": "failed",
                "error": (
                    f"{field_name}={supplied} 与 PALM 网格推导值 "
                    f"{expected_value} 不一致"
                ),
                "hint": f"省略 {field_name}，由 (n+1)*d 自动计算。",
            }, ensure_ascii=False)
        params[field_name] = expected_value

    center_x, center_y = project_lonlat(
        center_lon,
        center_lat,
        f"EPSG:{target_epsg}",
    )
    expected_origin_x = center_x - expected_width / 2.0
    expected_origin_y = center_y - expected_height / 2.0
    rotation = float(params.get("palmpy_rotation_angle", 0.0) or 0.0)
    if rotation != 0.0:
        return _json.dumps({
            "status": "failed",
            "error": "generate_palmpy_config 当前只支持 palmpy_rotation_angle=0。",
            "hint": "旋转域需要单独的几何推导与覆盖范围校验，不能手工填写原点绕过。",
        }, ensure_ascii=False)
    params["palmpy_origin_x"] = expected_origin_x
    params["palmpy_origin_y"] = expected_origin_y

    resolved_config_version_id = new_config_version_id()
    out_dir = _default_config_version_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        "palmpy_config",
        resolved_config_version_id,
    )

    aligned_inputs: dict[str, dict] = {}
    target_bounds = ",".join(
        str(value)
        for value in (
            expected_origin_x,
            expected_origin_y,
            expected_origin_x + expected_width,
            expected_origin_y + expected_height,
        )
    )
    expected_raster_width = int(params["palm_nx"]) + 1
    expected_raster_height = int(params["palm_ny"]) + 1
    try:
        from pyproj import Transformer as _Transformer

        _to_lonlat = _Transformer.from_crs(
            f"EPSG:{target_epsg}",
            "EPSG:4326",
            always_xy=True,
        )
        lon_min, lat_min = _to_lonlat.transform(expected_origin_x, expected_origin_y)
        lon_max, lat_max = _to_lonlat.transform(
            expected_origin_x + expected_width,
            expected_origin_y + expected_height,
        )
        clip_bbox_for_metadata = (
            f"{min(lon_min, lon_max)},{min(lat_min, lat_max)},"
            f"{max(lon_min, lon_max)},{max(lat_min, lat_max)}"
        )
    except Exception:
        degree_pad = max(expected_width, expected_height) / 111_000.0
        clip_bbox_for_metadata = (
            f"{center_lon - degree_pad},{center_lat - degree_pad},"
            f"{center_lon + degree_pad},{center_lat + degree_pad}"
        )

    for role, local_field, remote_field, resampling_method in (
        ("terrain", "palmpy_dhm_local_path", "palmpy_dhm_file", "bilinear"),
        ("landuse", "palmpy_landuse_local_path", "palmpy_landuse_file", "nearest"),
    ):
        flag_name = "enable_terrain" if role == "terrain" else "enable_landcover"
        if not params.get(flag_name, False):
            continue
        source_path = str(params.get(local_field) or "").strip()
        if not source_path:
            continue
        role_dir = "t" if role == "terrain" else "l"
        align_dir = (
            _default_case_artifact_dir(
                project_id,
                conversation_id,
                simulation_case_id,
                "pi",
            )
            / resolved_config_version_id
            / role_dir
        )
        result = _align_raster_to_grid(
            input_path=source_path,
            output_dir=str(align_dir),
            clip_bbox=clip_bbox_for_metadata,
            target_crs=f"EPSG:{target_epsg}",
            target_resolution_m=0.0,
            resampling=resampling_method,
            target_bounds=target_bounds,
            target_width=expected_raster_width,
            target_height=expected_raster_height,
        )
        if result.status != "succeeded":
            return _json.dumps({
                "status": "failed",
                "error": f"{role} 无法对齐到 PALM 静态网格: {result.message}",
                "hint": (
                    "请检查源 GIS 栅格是否覆盖 PALM 域，或重新准备覆盖范围更大的 "
                    "DEM/landuse。"
                ),
            }, ensure_ascii=False)
        data = result.data or {}
        params[local_field] = str(data.get("output") or source_path)
        aligned_inputs[role] = {
            "source": source_path,
            "aligned": params[local_field],
            "remote_file": str(params.get(remote_field) or ""),
            "width": data.get("width"),
            "height": data.get("height"),
            "resolution": data.get("resolution"),
            "target_crs": data.get("target_crs"),
            "target_bounds": target_bounds,
        }
        info(
            "[PALMPY] action=align_static_input "
            f"role={role} size={data.get('width')}x{data.get('height')} "
            f"target={expected_raster_width}x{expected_raster_height}"
        )

    # 从 user_config.yaml 读取 palmpy_input_dir 默认值
    import yaml as _yaml
    _cfg_path = _V4_ROOT / "config" / "user_config.yaml"
    try:
        _raw_cfg = _yaml.safe_load(_cfg_path.read_text(encoding="utf-8"))
        _data_cfg = _raw_cfg.get("data", {}) if _raw_cfg else {}
    except Exception:
        _data_cfg = {}
    _palmpy_input_remote = _data_cfg.get("palmpy_input_dir_remote", "")
    _remote_input_base = str(
        params.get("palmpy_input_dir") or _palmpy_input_remote or ""
    ).rstrip("/")
    if _remote_input_base:
        params["palmpy_input_dir"] = (
            f"{_remote_input_base}/config_versions/{resolved_config_version_id}"
        )
    params["palmpy_output_dir"] = "."
    params["palmpy_tmp_dir"] = "./tmp"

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

    config_path = out_dir / "palmpy.ini"
    config_path.write_text(content, encoding="utf-8")

    registered_artifact_id, registered_config_version_id = _register_config_artifact_and_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        config_version_id=resolved_config_version_id,
        parent_config_version_id=parent_config_version_id or None,
        artifact_id="",
        name="PALMPY config",
        config_type="palmpy_config",
        artifact_type="palmpy_config",
        files=[config_path],
        source_tool="generate_palmpy_config",
        metadata={
            "params_summary": {
                "palm_nx": params.get("palm_nx"),
                "palm_ny": params.get("palm_ny"),
            },
            "spatial_contract": {
                "target_epsg": target_epsg,
                "center_lon": center_lon,
                "center_lat": center_lat,
                "origin_x": params.get("palmpy_origin_x"),
                "origin_y": params.get("palmpy_origin_y"),
                "width_m": expected_width,
                "height_m": expected_height,
                "nx": int(params["palm_nx"]),
                "ny": int(params["palm_ny"]),
                "dx": float(params["palm_dx_m"]),
                "dy": float(params["palm_dy_m"]),
                "input_paths": {
                    "terrain": str(params.get("palmpy_dhm_local_path") or ""),
                    "landuse": str(params.get("palmpy_landuse_local_path") or ""),
                    "buildings": str(params.get("palmpy_building_local_path") or ""),
                },
                "input_files": {
                    "terrain": str(params.get("palmpy_dhm_file") or ""),
                    "landuse": str(params.get("palmpy_landuse_file") or ""),
                    "buildings": str(params.get("palmpy_building_file") or ""),
                },
                "remote_input_dir": str(params.get("palmpy_input_dir") or ""),
                "aligned_inputs": aligned_inputs,
            },
        },
    )

    import re as _re
    unresolved = _re.findall(r'\{\{\s*(\w+)\s*\}\}', content)

    return _json.dumps({
        "status": "succeeded",
        "config_dir": str(out_dir),
        "artifact_id": registered_artifact_id,
        "config_version_id": registered_config_version_id,
        "file": "palmpy.ini",
        "params_used": {
            "grid": {"nx": params.get("palm_nx"), "ny": params.get("palm_ny"),
                     "dx": params.get("palm_dx_m"), "dy": params.get("palm_dy_m")},
            "projection": {
                "epsg": target_epsg,
                "origin_x": params.get("palmpy_origin_x"),
                "origin_y": params.get("palmpy_origin_y"),
                "width_m": expected_width,
                "height_m": expected_height,
            },
            "terrain": params.get("enable_terrain", True),
            "landcover": params.get("enable_landcover", True),
            "buildings_2d": params.get("enable_buildings_2d", True),
            "buildings_3d": params.get("enable_buildings_3d", False),
            "canopy": params.get("enable_canopy", True),
            "pavement": params.get("enable_pavement", True),
        },
        "aligned_inputs": aligned_inputs,
        "unresolved_placeholders": unresolved if unresolved else None,
    }, ensure_ascii=False)


_handle_generate_palmpy_config.parameters = GENERATE_PALMPY_CONFIG_SCHEMA


VALIDATE_PALM_CONFIG_SCHEMA = {
    "type": "object",
    "properties": {
        "config_version_id": {
            "type": "string",
            "description": (
                "需要校验的 ConfigVersion ID。校验通过后该版本会自动激活；"
                "校验失败时会变为 rejected。"
            ),
        },
    },
    "required": ["config_version_id"],
}


@tool(name="validate_palm_config", show_result=True)
@log_tool("校验 PALM 配置版本")
def _handle_validate_palm_config(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    config_version_id: str,
) -> str:
    """校验 PALMPY、WRF4PALM 或 PALM 配置文件，并写回 ConfigVersion。"""
    # info("[tool calling]: validate_palm_config")
    allowed_types = {"palmpy_config", "wrf4palm_config", "palm_namelist"}
    config_version = get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        config_version_id,
    )
    if config_version is None:
        return json.dumps({"status": "error", "error": "ConfigVersion 不存在。"}, ensure_ascii=False)
    if config_version.config_type not in allowed_types:
        return json.dumps({
            "status": "error",
            "error": "validate_palm_config 只接受 palmpy_config、wrf4palm_config 或 palm_namelist。",
        }, ensure_ascii=False)

    try:
        begin_config_version_validation(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
        )
    except ValueError as exc:
        return json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)

    errors: list[str] = []
    warnings: list[str] = []
    spatial_report: dict | None = None
    checked_paths: list[str] = []
    for artifact_id in config_version.config_artifact_ids:
        artifact = get_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            artifact_id,
        )
        if artifact is None:
            errors.append(f"配置 Artifact 不存在: {artifact_id}")
            continue
        local_locations = [
            str(location.get("path") or "")
            for location in artifact.locations
            if location.get("kind") == "local_file"
        ]
        if not local_locations:
            errors.append(f"配置 Artifact 缺少本地文件: {artifact_id}")
            continue
        for raw_path in local_locations:
            path = Path(raw_path)
            if not path.is_file() or path.stat().st_size == 0:
                errors.append(f"配置文件不存在或为空: {path}")
                continue
            content = path.read_text(encoding="utf-8", errors="replace")
            if "{{" in content or "}}" in content:
                errors.append(f"配置文件存在未替换占位符: {path}")
                continue
            checked_paths.append(str(path))

            if config_version.config_type == "palmpy_config":
                spatial_contract = dict(
                    (config_version.metadata or {}).get("spatial_contract") or {}
                )
                configured_files = [
                    str(value or "").strip().replace("\\", "/")
                    for value in dict(
                        spatial_contract.get("input_files") or {}
                    ).values()
                    if str(value or "").strip()
                ]
                duplicate_files = sorted({
                    value
                    for value in configured_files
                    if configured_files.count(value) > 1
                })
                if duplicate_files:
                    errors.append(
                        "PALMPY GIS 输入文件名发生角色冲突: "
                        + ", ".join(duplicate_files)
                    )
                from app.functions.provider_palm_prep import (
                    validate_palmpy_spatial_inputs,
                )

                spatial_report = validate_palmpy_spatial_inputs(
                    str(path),
                    dict(spatial_contract.get("input_paths") or {}),
                    expected_grid={
                        "nx": spatial_contract.get("nx"),
                        "ny": spatial_contract.get("ny"),
                        "dx": spatial_contract.get("dx"),
                        "dy": spatial_contract.get("dy"),
                    },
                )
                errors.extend(spatial_report.get("errors") or [])
                warnings.extend(spatial_report.get("warnings") or [])
            elif config_version.config_type == "wrf4palm_config":
                errors.extend(_validate_wrf4palm_config_file(path))
            elif config_version.config_type == "palm_namelist":
                errors.extend(_validate_palm_namelist_file(path))

    passed = not errors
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
    report = {
        "config_version_id": config_version_id,
        "config_type": config_version.config_type,
        "validator": "validate_palm_config",
        "passed": passed,
        "checked_paths": checked_paths,
        "errors": errors,
        "warnings": warnings,
        "spatial_validation": spatial_report,
    }
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    validation_artifact = register_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        artifact_id=validation_artifact_id,
        name=f"{config_version.config_type} validation report",
        artifact_type="palm_config_validation",
        workflow_step_id=workflow_step_id,
        locations=[{"kind": "local_file", "path": str(report_path)}],
        lifecycle_status="available",
        source={"tool": "validate_palm_config"},
        metadata={"config_version_id": config_version_id, "passed": passed},
    )
    try:
        updated = record_config_version_validation(
            project_id,
            conversation_id,
            simulation_case_id,
            config_version_id,
            validation_artifact.artifact_id,
            passed=passed,
        )
        if passed:
            updated = activate_config_version(
                project_id,
                conversation_id,
                simulation_case_id,
                config_version_id,
            )
    except ValueError as exc:
        return json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False)

    return json.dumps({
        "status": "succeeded" if passed else "failed",
        "config_version": updated.to_dict() if updated else None,
        "validation_artifact_id": validation_artifact.artifact_id,
        "checked_paths": checked_paths,
        "errors": errors,
        "warnings": warnings,
        "spatial_validation": spatial_report,
        "activated": bool(updated and updated.lifecycle_status == "active"),
    }, ensure_ascii=False)


_handle_validate_palm_config.parameters = VALIDATE_PALM_CONFIG_SCHEMA


# ── 工具 1b. 生成 WRF4PALM 配置 ────────────────────────────────────


GENERATE_WRF4PALM_CONFIG_SCHEMA = {
    "type": "object",
    "properties": {
        "params_json": {
            "type": "string",
            "description": (
                "WRF4PALM 配置参数的 JSON 字符串（仅影响 wrf4palm.ini）。\n"
                "必填: palm_nx, palm_ny, palm_nz, palm_dx_m, palm_dy_m, "
                "center_lat, center_lon, origin_date_time, end_time, "
                "dynamic_ts_seconds。\n"
                "常用: dz_stretch_factor, dz_stretch_level, dz_max, "
                "dz_soil, soil_moisture_default, wrf_output_pattern, "
                "wrf4palm_geostrophic, palm_z_origin。\n"
                "系统会由中心经纬度确定 UTM 投影，由 palm_nx/palm_ny 推导 "
                "WRF4PALM 网格点数，并由 origin_date_time/end_time 推导起止时间。\n"
                "palm_z_origin 必须来自 PALMPY static driver 日志中的 origin_z；"
                "如果还没有 static driver，可使用 prepare_wrf4palm_data 返回的 "
                "recommended_palm_z_origin；只有确认平坦地形且 static driver "
                "未发生地形下移时才可为 0。\n"
            ),
        },
        "simulation_case_id": {
            "type": "string",
            "description": "SimulationCase ID",
        },
    },
    "required": ["params_json"],
}


@tool(name="generate_wrf4palm_config", show_result=True)
@log_tool("生成 WRF4PALM 配置")
def _handle_generate_wrf4palm_config(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    params_json: str,
    parent_config_version_id: str = "",
) -> str:
    """根据参数生成 wrf4palm.ini 配置文件。

    wrf4palm.ini 配置 WRF4PALM 插值阶段，将 WRF 输出插值到 PALM 网格。
    运行 run_wrf4palm 之前必须先调用此工具。
    """
    # info("[tool calling]: generate_wrf4palm_config")
    import json as _json

    try:
        params = _json.loads(params_json)
    except _json.JSONDecodeError as e:
        return _json.dumps({"status": "failed", "error": f"params_json 解析失败: {e}"}, ensure_ascii=False)

    if not isinstance(params, dict):
        return _json.dumps({"status": "failed", "error": "params_json 必须是一个 JSON 对象"}, ensure_ascii=False)

    params, applied_aliases, unknown = _normalize_wrf4palm_params(params)
    if unknown:
        return _json.dumps({
            "status": "failed",
            "error": f"WRF4PALM 工具参数包含未知字段: {unknown}",
            "hint": (
                "不要把 wrf4palm.ini 的节内字段名直接作为工具入参。"
                "请使用工具 Schema 中列出的字段；例如 geostrophic 应写为 "
                "wrf4palm_geostrophic，msoil 应写为 soil_moisture_default。"
            ),
            "unknown_fields": unknown,
            "accepted_fields": sorted(_WRF4PALM_CONFIG_KEYS),
            "accepted_aliases": dict(_WRF4PALM_PARAM_ALIASES),
        }, ensure_ascii=False)

    missing = [k for k in _REQUIRED_WRF4PALM_KEYS if k not in params]
    if missing:
        return _json.dumps({
            "status": "failed",
            "error": f"缺少必填 WRF4PALM 参数: {missing}",
            "hint": "请提供 palm_nx, palm_ny, palm_nz, palm_dx_m, palm_dy_m, "
                    "center_lat, center_lon, origin_date_time, "
                    "end_time, dynamic_ts_seconds。垂直网格可用 palm_dz_m（近地面"
                    "层厚）与 palm_zmax（目标域顶）控制，工具会自动推导 palm_nz。",
        }, ensure_ascii=False)

    _warn_unknown_params(params)
    warnings: list[str] = []
    try:
        from datetime import datetime, timedelta, timezone

        origin_text = str(params["origin_date_time"]).strip()
        if origin_text.upper().endswith(" UTC"):
            origin_text = origin_text[:-4] + "+00:00"
        if len(origin_text) >= 3 and origin_text[-3] in "+-" and origin_text[-2:].isdigit():
            origin_text += ":00"
        start_dt = datetime.fromisoformat(origin_text)
        if start_dt.tzinfo is not None:
            start_dt = start_dt.astimezone(timezone.utc).replace(tzinfo=None)
        duration_seconds = float(params["end_time"])
        dynamic_ts = float(params["dynamic_ts_seconds"])
        if duration_seconds <= 0 or dynamic_ts <= 0:
            raise ValueError("end_time 和 dynamic_ts_seconds 必须大于 0")
        end_dt = start_dt + timedelta(seconds=duration_seconds)
        if start_dt.minute or start_dt.second or start_dt.microsecond:
            raise ValueError(
                "当前 WRF4PALM 版本的起始配置只支持整点时刻"
            )
        if end_dt.minute or end_dt.second or end_dt.microsecond:
            rounded_end_dt = end_dt.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            warnings.append(
                "WRF4PALM 动态驱动结束时间已从 "
                f"{end_dt.isoformat()} 向上取整到 {rounded_end_dt.isoformat()}；"
                "PALM 主模拟时长仍由 palm_p3d 的 end_time 控制。"
            )
            end_dt = rounded_end_dt
    except (TypeError, ValueError) as exc:
        return _json.dumps({
            "status": "failed",
            "error": f"WRF4PALM 时间契约无效: {exc}",
        }, ensure_ascii=False)

    try:
        case = get_simulation_case(project_id, conversation_id, simulation_case_id)
        metadata = dict(case.metadata or {}) if case else {}
        domain = metadata.get("simulation_domain") or {}
        if not isinstance(domain, dict):
            domain = {}
        domain_requirement = metadata.get("domain_requirement") or {}
        if not isinstance(domain_requirement, dict):
            domain_requirement = {}
        expected_lat = (
            domain.get("center_lat")
            or domain.get("latitude")
            or domain_requirement.get("center_lat")
            or domain_requirement.get("latitude")
        )
        expected_lon = (
            domain.get("center_lon")
            or domain.get("longitude")
            or domain_requirement.get("center_lon")
            or domain_requirement.get("longitude")
        )
        if expected_lat is not None and abs(float(params["center_lat"]) - float(expected_lat)) > 0.005:
            return _json.dumps({
                "status": "failed",
                "error": (
                    f"center_lat={params['center_lat']} 与 SimulationCase 中心纬度 "
                    f"{expected_lat} 不一致"
                ),
                "hint": "WRF4PALM 必须使用 PALM SimulationCase 或 static driver 的精确中心点，不要四舍五入。",
            }, ensure_ascii=False)
        if expected_lon is not None and abs(float(params["center_lon"]) - float(expected_lon)) > 0.005:
            return _json.dumps({
                "status": "failed",
                "error": (
                    f"center_lon={params['center_lon']} 与 SimulationCase 中心经度 "
                    f"{expected_lon} 不一致"
                ),
                "hint": "WRF4PALM 必须使用 PALM SimulationCase 或 static driver 的精确中心点，不要四舍五入。",
            }, ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        return _json.dumps({
            "status": "failed",
            "error": f"WRF4PALM 空间契约无效: {exc}",
        }, ensure_ascii=False)

    geostrophic = str(params.get("wrf4palm_geostrophic", "z")).strip().lower()
    if geostrophic not in {"z", "p"}:
        return _json.dumps({
            "status": "failed",
            "error": "wrf4palm_geostrophic 只能是 'z' 或 'p'",
            "hint": "优先使用 'z'；只有明确证据说明压力坐标方案更合适时才使用 'p'。",
        }, ensure_ascii=False)
    params["wrf4palm_geostrophic"] = geostrophic

    for axis in ("x", "y"):
        palm_key = f"palm_n{axis}"
        wrf4palm_key = f"wrf4palm_n{axis}"
        expected = int(params[palm_key]) + 1
        supplied = params.get(wrf4palm_key)
        if supplied not in (None, "") and int(supplied) != expected:
            return _json.dumps({
                "status": "failed",
                "error": (
                    f"{wrf4palm_key}={supplied} 与 {palm_key}={params[palm_key]} "
                    f"的索引约定不一致，应为 {expected}"
                ),
                "hint": f"省略 {wrf4palm_key}，由 {palm_key}+1 自动推导。",
            }, ensure_ascii=False)
        params[wrf4palm_key] = expected

    from app.functions.provider_palm_prep import utm_epsg_for_lonlat

    expected_projection = (
        f"epsg:{utm_epsg_for_lonlat(float(params['center_lon']), float(params['center_lat']))}"
    )
    supplied_projection = str(params.get("palm_proj") or "").strip().lower()
    if supplied_projection and supplied_projection != expected_projection:
        return _json.dumps({
            "status": "failed",
            "error": (
                f"palm_proj={supplied_projection} 与中心点自动选择的 "
                f"{expected_projection} 不一致"
            ),
            "hint": "省略 palm_proj，由中心经纬度自动选择本地 UTM 分区。",
        }, ensure_ascii=False)
    params["palm_proj"] = expected_projection

    derived_time_fields = {
        "wrf_start_year": start_dt.year,
        "wrf_start_month": start_dt.month,
        "wrf_start_day": start_dt.day,
        "wrf_start_hour": start_dt.hour,
        "wrf_end_year": end_dt.year,
        "wrf_end_month": end_dt.month,
        "wrf_end_day": end_dt.day,
        "wrf_end_hour": end_dt.hour,
    }
    for field_name, expected in derived_time_fields.items():
        supplied = params.get(field_name)
        if supplied not in (None, "") and int(supplied) != expected:
            return _json.dumps({
                "status": "failed",
                "error": (
                    f"{field_name}={supplied} 与 origin_date_time/end_time "
                    f"推导值 {expected} 不一致"
                ),
                "hint": "省略 WRF 起止年月日时字段，由统一时间契约自动推导。",
            }, ensure_ascii=False)
        params[field_name] = expected
    params["wrf_output_path"] = "./wrf_output/"
    if float(params.get("palm_z_origin") or 0.0) == 0.0:
        warnings.append(
            "palm_z_origin=0 仅适用于无地形下移的 static driver；"
            "若 PALMPY 日志包含 origin_z，必须改用该值。"
        )

    resolved_config_version_id = new_config_version_id()
    out_dir = _default_config_version_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        "wrf4palm_config",
        resolved_config_version_id,
    )

    try:
        params = _derive_wrf4palm_vertical(params, warnings)
    except ValueError as exc:
        return _json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)

    vars_dict = _build_vars_dict(params)

    from app.services.namelist_renderer import _FALLBACK_WRF4PALM
    content = _render_template(_FALLBACK_WRF4PALM, vars_dict)
    config_path = out_dir / "wrf4palm.ini"
    config_path.write_text(content, encoding="utf-8")

    registered_artifact_id, registered_config_version_id = _register_config_artifact_and_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        config_version_id=resolved_config_version_id,
        parent_config_version_id=parent_config_version_id or None,
        artifact_id="",
        name="WRF4PALM config",
        config_type="wrf4palm_config",
        artifact_type="wrf4palm_config",
        files=[config_path],
        source_tool="generate_wrf4palm_config",
        metadata={
            "wrf_output_path": params.get("wrf_output_path", ""),
            "palm_z_origin": params.get("palm_z_origin"),
            "center_lat": params.get("center_lat"),
            "center_lon": params.get("center_lon"),
            "palm_proj": params.get("palm_proj"),
            "palm_nx": params.get("palm_nx"),
            "palm_ny": params.get("palm_ny"),
        },
    )

    import re as _re
    unresolved = _re.findall(r'\{\{\s*(\w+)\s*\}\}', content)

    return _json.dumps({
        "status": "succeeded",
        "config_dir": str(out_dir),
        "artifact_id": registered_artifact_id,
        "config_version_id": registered_config_version_id,
        "file": "wrf4palm.ini",
        "warnings": warnings,
        "applied_aliases": applied_aliases,
        "unresolved_placeholders": unresolved if unresolved else None,
    }, ensure_ascii=False)


# ── 工具 1c. 生成 PALM namelist ────────────────────────────────────


GENERATE_PALM_NAMELIST_SCHEMA = {
    "type": "object",
    "properties": {
        "params_json": {
            "type": "string",
            "description": (
                "PALM 模拟器 namelist 参数的 JSON 字符串（仅影响 palm_p3d）。\n"
                "必填: palm_nx, palm_ny, palm_nz, palm_dx_m, palm_dy_m, "
                "end_time, origin_date_time, output_dt。\n"
                "常用: radiation_scheme, surface_type, vegetation_type, soil_type, "
                "roughness_length, data_output, data_output_pr, avg_dt, "
                "albedo_type, constant_albedo, building_type, "
                "create_disturbances, dt_run_control, palm_psolver。"
                "也可用 psolver 作为 palm_psolver 的别名。\n"
            ),
        },
        "simulation_case_id": {
            "type": "string",
            "description": "SimulationCase ID",
        },
    },
    "required": ["params_json"],
}


@tool(name="generate_palm_namelist", show_result=True)
@log_tool("生成 PALM namelist")
def _handle_generate_palm_namelist(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    params_json: str,
    parent_config_version_id: str = "",
) -> str:
    """根据参数生成 palm_p3d（PALM 模拟器 namelist）。

    palm_p3d 配置 PALM 大涡模拟的运行参数（时间步、物理方案、输出变量等）。
    运行 run_palm 之前必须先调用此工具。
    """
    # info("[tool calling]: generate_palm_namelist")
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

    resolved_config_version_id = new_config_version_id()
    out_dir = _default_config_version_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        "palm_namelist",
        resolved_config_version_id,
    )

    vars_dict = _build_vars_dict(params)

    from app.services.namelist_renderer import _FALLBACK_PALM
    content = _render_template(_FALLBACK_PALM, vars_dict)
    config_path = out_dir / "palm_p3d"
    config_path.write_text(content, encoding="utf-8")
    preflight_errors = _validate_palm_namelist_file(config_path)
    if preflight_errors:
        return _json.dumps({
            "status": "failed",
            "error": "生成的 PALM namelist 未通过版本兼容预检查。",
            "errors": preflight_errors,
            "compatibility_profile": _PALM_NAMELIST_PROFILE,
        }, ensure_ascii=False)

    registered_artifact_id, registered_config_version_id = _register_config_artifact_and_version(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        config_version_id=resolved_config_version_id,
        parent_config_version_id=parent_config_version_id or None,
        artifact_id="",
        name="PALM namelist",
        config_type="palm_namelist",
        artifact_type="palm_namelist",
        files=[config_path],
        source_tool="generate_palm_namelist",
        metadata={
            "end_time": params.get("end_time"),
            "origin_date_time": params.get("origin_date_time"),
            "compatibility_profile": _PALM_NAMELIST_PROFILE,
        },
    )

    import re as _re
    unresolved = _re.findall(r'\{\{\s*(\w+)\s*\}\}', content)

    return _json.dumps({
        "status": "succeeded",
        "config_dir": str(out_dir),
        "artifact_id": registered_artifact_id,
        "config_version_id": registered_config_version_id,
        "file": "palm_p3d",
        "params_used": {
            "grid": {"nx": params.get("palm_nx"), "ny": params.get("palm_ny"), "nz": params.get("palm_nz"),
                     "dx": params.get("palm_dx_m"), "dy": params.get("palm_dy_m"), "dz": params.get("palm_dz_m")},
            "surface": {"type": params.get("surface_type"), "veg": params.get("vegetation_type"),
                        "soil": params.get("soil_type")},
            "radiation": {"scheme": params.get("radiation_scheme"), "albedo": params.get("albedo_type")},
        },
        "unresolved_placeholders": unresolved if unresolved else None,
        "compatibility_profile": _PALM_NAMELIST_PROFILE,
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
    # info("[tool calling]: check_palm_env")
    try:
        exe, env = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    checks = {}

    # PALMPY 目录和入口。
    if scope in ("all", "palmpy"):
        path = env["palmpy_dir"]
        ec, out, _ = exe.execute(
            f"test -e {shlex.quote(path)} && echo OK || echo MISSING"
        )
        checks["PALMPY 目录"] = {"path": path, "exists": "OK" in out}
        entry = f"{path.rstrip('/')}/static generator/make_static.py"
        _, out, _ = exe.execute(
            f"test -f {shlex.quote(entry)} && echo OK || echo MISSING"
        )
        checks["PALMPY 执行入口"] = {
            "path": entry,
            "exists": "OK" in out,
        }
        python_path = env.get("palmpy_python", "python3")
        _, py_out, _ = exe.execute(
            f"test -x {shlex.quote(python_path)} && echo OK || "
            f"(command -v {shlex.quote(python_path)} >/dev/null 2>&1 && echo OK || echo MISSING)"
        )
        checks["PALMPY Python"] = {
            "path": python_path,
            "exists": "OK" in py_out,
        }
        deps_script = "\n".join([
            "import importlib, json",
            "mods = ['geopandas', 'osgeo', 'rasterio', 'netCDF4', 'xarray', 'pyproj', 'shapely']",
            "result = {}",
            "for mod in mods:",
            "    try:",
            "        imported = importlib.import_module(mod)",
            "        result[mod] = {'ok': True, 'version': getattr(imported, '__version__', '')}",
            "    except Exception as exc:",
            "        result[mod] = {'ok': False, 'error': repr(exc)}",
            "print(json.dumps(result))",
        ])
        _, dep_out, dep_err = exe.execute(
            f"{shlex.quote(python_path)} -c {shlex.quote(deps_script)}"
        )
        try:
            dep_report = json.loads((dep_out or "").strip())
        except json.JSONDecodeError:
            dep_report = {
                "error": (dep_err or dep_out or "PALMPY Python 依赖检查无输出").strip()
            }
        for dep_name, dep_info in dep_report.items():
            if dep_name == "error":
                checks["PALMPY Python 依赖检查"] = {
                    "exists": False,
                    "error": str(dep_info),
                }
                continue
            checks[f"PALMPY Python 模块 {dep_name}"] = {
                "exists": bool(dep_info.get("ok")),
                "version": dep_info.get("version", ""),
                "error": dep_info.get("error", ""),
            }

    # WRF4PALM 目录和真实执行入口。
    if scope in ("all", "wrf4palm"):
        path = env["wrf4palm_dir"]
        ec, out, _ = exe.execute(
            f"test -e {shlex.quote(path)} && echo OK || echo MISSING"
        )
        checks["WRF4PALM 目录"] = {"path": path, "exists": "OK" in out}

        entry = env["wrf4palm_entry"]
        _, out, _ = exe.execute(
            f"test -f {shlex.quote(entry)} && echo OK || echo MISSING"
        )
        checks["WRF4PALM 执行入口"] = {
            "path": entry,
            "exists": "OK" in out,
        }

    # PALM 标准运行入口和配置（在 palm / all 场景下检查）
    if scope in ("all", "palm"):
        for key, label in [
            ("palmrun_path", "PALM palmrun 入口"),
            ("palm_config_path", "PALM 运行配置"),
            ("palm_jobs_dir", "PALM JOBS 目录"),
        ]:
            p = env[key]
            _, out, _ = exe.execute(
                f"test -e {shlex.quote(p)} && echo OK || echo MISSING"
            )
            checks[label] = {"path": p, "exists": "OK" in out}

        _, mpi_out, _ = exe.execute(
            "command -v mpirun 2>/dev/null || echo MISSING"
        )
        mpi_path = mpi_out.strip()
        checks["PALM MPI 入口"] = {
            "path": mpi_path,
            "exists": bool(mpi_path and "MISSING" not in mpi_path),
        }
        for key, label in [
            ("rrtmg_lw_path", "PALM RRTMG 长波输入"),
            ("rrtmg_sw_path", "PALM RRTMG 短波输入"),
        ]:
            p = env[key]
            _, out, _ = exe.execute(
                f"test -s {shlex.quote(p)} && echo OK || echo MISSING"
            )
            checks[label] = {"path": p, "exists": "OK" in out}
        _, version_out, _ = exe.execute(
            "grep -R \"Version: PALM\" "
            f"{shlex.quote(env['palm_jobs_dir'].rstrip('/'))}/*/MONITORING/wpagent_palmrun.log "
            "2>/dev/null | tail -1"
        )
        detected_version = ""
        if version_out:
            import re as _re

            match = _re.search(r"Version:\s*(PALM\s+[0-9.]+)", version_out)
            if match:
                detected_version = match.group(1)
        checks["PALM 版本"] = {
            "version": detected_version or "unknown",
            "source": "latest wpagent_palmrun.log" if detected_version else "",
            "compatibility_profile": _PALM_NAMELIST_PROFILE,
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
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "workflow_step_id": {"type": "string", "description": "WorkflowStep ID"},
        "software_run_id": {"type": "string", "description": "SoftwareRun ID，留空时自动创建"},
        "run_index": {"type": "integer", "description": "内部远程运行编号，留空时自动生成"},
        "input_artifact_ids": {
            "type": "array",
            "items": {"type": "string"},
            "description": "本次运行真实使用的 driver、WRF 输出或 GIS 输入 Artifact ID",
        },
        "mpi_ranks_override": {
            "type": "integer",
            "description": (
                "仅覆盖本次 PALM 运行的 MPI 进程数上限。默认 0，表示自动探测远程核心数"
                "并按当前网格测算最优处理器布局（网格分解约束内尽可能多用核心）。"
                "smoke test 可传 1 做链路快速验证；正式运行除非必要不得传 1，应使用自动测算结果。"
            ),
        },
        "auto_collect_outputs": {
            "type": "boolean",
            "description": "PALM 成功完成后是否自动下载并登记输出，默认 true",
        },
        "delete_remote_after_collect": {
            "type": "boolean",
            "description": "自动收集成功后是否删除本次远程运行目录，默认 true",
        },
    },
    "required": ["project_id", "conversation_id", "simulation_case_id", "workflow_step_id"],
}


@tool(name="run_palmpy", show_result=True)
@log_tool("运行 PALMPY 预处理")
def _handle_run_palmpy(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    software_run_id: str = "",
    run_index: int = 0,
    input_artifact_ids: list[str] | None = None,
) -> str:
    """在远程服务器上单独执行 PALMPY 预处理。

    PALMPY 读取 palmpy.ini，将 GIS 静态数据转为 PALM 的静态输入文件。
    此工具不执行 WRF4PALM 或 PALM 主模拟，适合先预处理再手动检查。

    前置条件: 已通过 generate_palmpy_config 生成 palmpy.ini
    输出: PALM 静态输入文件（地形、地表分类、建筑等）
    """
    # info("[tool calling]: run_palmpy")
    try:
        software_run = ensure_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            "PALMPY",
            software_run_id=software_run_id,
            internal_run_index=run_index,
            description="PALMPY 静态数据预处理运行。",
        )
        software_run, resolved_config_dir = bind_software_run_inputs(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            required_config_types=["palmpy_config"],
            input_artifact_ids=input_artifact_ids,
        )
        _, missing_types, _ = _remote_artifact_inputs(
            project_id,
            conversation_id,
            simulation_case_id,
            input_artifact_ids,
            required_types={"palm_data_upload"},
        )
        if missing_types:
            raise ValueError(
                "run_palmpy 必须通过 input_artifact_ids 绑定本配置版本的 "
                "palm_data_upload Artifact"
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
        return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)

    from app.functions.provider_palm import execute_palmpy

    update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run.software_run_id,
        lifecycle_status="running",
        metadata={"config_dir": resolved_config_dir},
    )
    result = execute_palmpy(
        case_id=simulation_case_id,
        config_dir=resolved_config_dir,
        software_run_id=software_run.software_run_id,
    )

    if result.status == "succeeded":
        data = result.data or {}
        remote_dir = data.get("remote_run_dir", "") or data.get("palmpy_dir", "")
        output_files = list(data.get("output_files") or [])
        log_paths = list(data.get("log_paths") or [])
        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            lifecycle_status="completed",
            metadata={
                "config_dir": resolved_config_dir,
                "remote_run_dir": remote_dir,
                "output_files": output_files,
                "output_verification": data.get("palmpy", {}).get(
                    "output_verification", {}
                ),
            },
        ) or software_run
        if remote_dir:
            register_software_run_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                ref_type="remote_run_directory",
                provider="ssh",
                external_id=software_run.software_run_id,
                uri=remote_dir,
                description="PALMPY 远程运行和静态驱动目录。",
            )
            for output_file in output_files:
                register_software_run_output_artifact(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    software_run.software_run_id,
                    workflow_step_id=workflow_step_id,
                    name=f"PALMPY static driver for {software_run.software_run_id}",
                    description="已通过 NetCDF 可读性验收的 PALMPY 静态驱动。",
                    artifact_type="palm_static_driver",
                    remote_file_path=output_file,
                    metadata={
                        "remote_run_dir": remote_dir,
                        "output_files": output_files,
                        "verification": data.get("palmpy", {}).get(
                            "output_verification", {}
                        ),
                    },
                )
            register_software_run_log_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                workflow_step_id=workflow_step_id,
                software_name="PALMPY",
                remote_paths=log_paths,
            )
        updated_run = get_software_run(
            project_id, conversation_id, simulation_case_id, software_run.software_run_id
        ) or updated_run
        return json.dumps({
            "status": "succeeded",
            "software_run_id": software_run.software_run_id,
            "software_run": updated_run.to_dict(),
            "message": result.message,
            "palmpy_ec": data.get("palmpy", {}).get("ec", 0),
            "palmpy_dir": remote_dir,
            "output_files": output_files,
        }, ensure_ascii=False)
    else:
        data = result.data or {}
        failure_info = data.get("palmpy", {})
        remote_dir = failure_info.get("remote_run_dir", "")
        log_paths = list(failure_info.get("log_paths") or [])
        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            lifecycle_status="failed",
            metadata={
                "config_dir": resolved_config_dir,
                "remote_run_dir": remote_dir,
                "failure_reason": result.message,
                "failure_stage": "provider_or_output_validation",
            },
        ) or software_run
        if remote_dir:
            register_software_run_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                ref_type="remote_run_directory",
                provider="ssh",
                external_id=software_run.software_run_id,
                uri=remote_dir,
                description="失败的 PALMPY 独立远程运行目录。",
            )
        register_software_run_log_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            workflow_step_id=workflow_step_id,
            software_name="PALMPY",
            remote_paths=log_paths,
        )
        return json.dumps({
            "status": "failed",
            "software_run_id": software_run.software_run_id,
            "software_run": updated_run.to_dict(),
            "error": result.message,
            "palmpy": data.get("palmpy", {}),
        }, ensure_ascii=False)


# ── 工具 4. 运行 WRF4PALM ──────────────────────────────────────────────


@tool(name="run_wrf4palm", show_result=True)
@log_tool("运行 WRF4PALM 插值")
def _handle_run_wrf4palm(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    software_run_id: str = "",
    run_index: int = 0,
    input_artifact_ids: list[str] | None = None,
) -> str:
    """在远程服务器上单独执行 WRF4PALM 插值。

    WRF4PALM 读取 wrf4palm.ini，将 WRF 输出（wrfout）插值到 PALM 网格上。

    前置条件: 已有 WRF 模拟结果（wrfout 文件）
    输出: PALM 初始场和边界条件
    """
    # info("[tool calling]: run_wrf4palm")
    try:
        software_run = ensure_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            "WRF4PALM",
            software_run_id=software_run_id,
            internal_run_index=run_index,
            description="WRF4PALM 动态边界插值运行。",
        )
        software_run, resolved_config_dir = bind_software_run_inputs(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            required_config_types=["wrf4palm_config"],
            input_artifact_ids=input_artifact_ids,
        )
        remote_inputs, missing_types, _ = _remote_artifact_inputs(
            project_id,
            conversation_id,
            simulation_case_id,
            input_artifact_ids,
            required_types={"wrf4palm_input"},
        )
        if missing_types:
            raise ValueError(
                "run_wrf4palm 必须通过 input_artifact_ids 绑定 "
                "prepare_wrf4palm_data 返回的 wrf4palm_input Artifact"
            )
        wrf4palm_input_metadata = _wrf4palm_input_metadata(
            project_id,
            conversation_id,
            simulation_case_id,
            input_artifact_ids,
        )
        z_origin_hint = wrf4palm_input_metadata.get(
            "recommended_palm_z_origin"
        )
        try:
            recommended_z_origin = (
                float(z_origin_hint)
                if z_origin_hint not in (None, "")
                else None
            )
        except (TypeError, ValueError):
            recommended_z_origin = None
        runtime_config_patch = _bind_wrf4palm_runtime_input(
            resolved_config_dir,
            recommended_palm_z_origin=recommended_z_origin,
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
        return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)

    from app.functions.provider_palm import execute_wrf4palm

    update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run.software_run_id,
        lifecycle_status="running",
        metadata={
            "config_dir": resolved_config_dir,
            "runtime_config_patch": runtime_config_patch,
        },
    )
    result = execute_wrf4palm(
        case_id=simulation_case_id,
        config_dir=resolved_config_dir,
        software_run_id=software_run.software_run_id,
        input_remote_paths=remote_inputs,
    )

    if result.status == "succeeded":
        data = result.data or {}
        remote_dir = data.get("remote_run_dir", "") or data.get("wrf4palm_dir", "")
        output_files = list(data.get("output_files") or [])
        log_paths = list(data.get("log_paths") or [])
        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            lifecycle_status="completed",
            metadata={
                "config_dir": resolved_config_dir,
                "remote_run_dir": remote_dir,
                "output_files": output_files,
            },
        ) or software_run
        if remote_dir:
            register_software_run_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                ref_type="remote_run_directory",
                provider="ssh",
                external_id=software_run.software_run_id,
                uri=remote_dir,
                description="WRF4PALM 远程运行和动态驱动目录。",
            )
            for output_file in output_files:
                register_software_run_output_artifact(
                    project_id,
                    conversation_id,
                    simulation_case_id,
                    software_run.software_run_id,
                    workflow_step_id=workflow_step_id,
                    name=f"WRF4PALM dynamic driver for {software_run.software_run_id}",
                    description="已通过 NetCDF 可读性验收的 WRF4PALM 动态驱动。",
                    artifact_type="palm_dynamic_driver",
                    remote_file_path=output_file,
                    metadata={
                        "remote_run_dir": remote_dir,
                        "output_files": output_files,
                    },
                )
            register_software_run_log_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                workflow_step_id=workflow_step_id,
                software_name="WRF4PALM",
                remote_paths=log_paths,
            )
        updated_run = get_software_run(
            project_id, conversation_id, simulation_case_id, software_run.software_run_id
        ) or updated_run
        return json.dumps({
            "status": "succeeded",
            "software_run_id": software_run.software_run_id,
            "software_run": updated_run.to_dict(),
            "message": result.message,
            "wrf4palm_ec": data.get("wrf4palm", {}).get("ec", 0),
            "wrf4palm_dir": remote_dir,
            "output_files": output_files,
        }, ensure_ascii=False)
    else:
        data = result.data or {}
        failure_info = data.get("wrf4palm", {})
        remote_dir = failure_info.get("remote_run_dir", "")
        log_paths = list(failure_info.get("log_paths") or [])
        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            lifecycle_status="failed",
            metadata={
                "config_dir": resolved_config_dir,
                "remote_run_dir": remote_dir,
                "failure_reason": result.message,
                "failure_stage": "provider_or_output_validation",
            },
        ) or software_run
        if remote_dir:
            register_software_run_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                ref_type="remote_run_directory",
                provider="ssh",
                external_id=software_run.software_run_id,
                uri=remote_dir,
                description="失败的 WRF4PALM 独立远程运行目录。",
            )
        register_software_run_log_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            workflow_step_id=workflow_step_id,
            software_name="WRF4PALM",
            remote_paths=log_paths,
        )
        return json.dumps({
            "status": "failed",
            "software_run_id": software_run.software_run_id,
            "software_run": updated_run.to_dict(),
            "error": result.message,
            "wrf4palm": data.get("wrf4palm", {}),
        }, ensure_ascii=False)


# ── 工具 5. 运行 PALM 主模拟 ────────────────────────────────────────────


@tool(name="run_palm", show_result=True)
@log_tool("运行 PALM 模拟")
def _handle_run_palm(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    software_run_id: str = "",
    run_index: int = 0,
    input_artifact_ids: list[str] | None = None,
    mpi_ranks_override: int = 0,
    auto_collect_outputs: bool = True,
    delete_remote_after_collect: bool = True,
) -> str:
    """在远程服务器上执行 PALM 主模拟（LES 大涡模拟），并维护 SoftwareRun 生命周期。

    PALM 读取 palm_p3d namelist，使用 mpirun 并行运行模拟。
    内部远程目录编号写入 SoftwareRun.metadata.internal_run_index。

    前置条件:
      - PALM 二进制已就绪（check_palm_env 验证通过）
      - palm_p3d namelist 已生成（generate_palm_config）
      - （可选）PALMPY 静态数据和/或 WRF4PALM 边界条件已就绪
    """
    # info("[tool calling]: run_palm")
    try:
        software_run = ensure_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            workflow_step_id,
            "PALM",
            software_run_id=software_run_id,
            internal_run_index=run_index,
            description="PALM 大涡模拟软件运行。",
        )
        trial_index = internal_run_index(software_run)
        software_run, resolved_config_dir = bind_software_run_inputs(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            required_config_types=["palm_namelist"],
            input_artifact_ids=input_artifact_ids,
        )
        _, missing_types, remote_inputs_by_type = _remote_artifact_inputs(
            project_id,
            conversation_id,
            simulation_case_id,
            input_artifact_ids,
            required_types={"palm_static_driver", "palm_dynamic_driver"},
        )
        if missing_types:
            raise ValueError(
                "run_palm 缺少必需输入 Artifact 类型: "
                + ", ".join(missing_types)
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
        return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)

    from app.functions.provider_palm import execute_palm

    update_software_run(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run.software_run_id,
        lifecycle_status="running",
        metadata={
            "internal_run_index": trial_index,
            "config_dir": resolved_config_dir,
            "mpi_ranks_override": mpi_ranks_override or None,
        },
    )

    result = execute_palm(
        case_id=simulation_case_id,
        trial_index=trial_index,
        config_dir=resolved_config_dir,
        software_run_id=software_run.software_run_id,
        input_remote_paths_by_type=remote_inputs_by_type,
        mpi_ranks_override=mpi_ranks_override or None,
    )

    if result.status == "succeeded":
        data = result.data or {}
        palm_info = data.get("palm", {})
        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            lifecycle_status="completed",
            metadata={
                "internal_run_index": trial_index,
                "config_dir": resolved_config_dir,
                "output_count": palm_info.get("output_count", 0),
                "remote_status": "completed",
                "process_running": False,
                "trial_archive": palm_info.get("trial_archive", ""),
                "remote_run_dir": palm_info.get("palm_run_dir", ""),
                "process_id": palm_info.get("process_id", ""),
                "output_files": palm_info.get("output_files", []),
            },
        ) or software_run
        remote_dir = palm_info.get("trial_archive", "") or palm_info.get("palm_run_dir", "")
        if remote_dir:
            register_software_run_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                ref_type="remote_run_directory",
                provider="ssh",
                external_id=software_run.software_run_id,
                uri=remote_dir,
                description="PALM 本次远程运行目录。",
            )
            output_files = list(palm_info.get("output_files") or [])
            if not (auto_collect_outputs and delete_remote_after_collect):
                for output_file in output_files:
                    register_software_run_output_artifact(
                        project_id,
                        conversation_id,
                        simulation_case_id,
                        software_run.software_run_id,
                        workflow_step_id=workflow_step_id,
                        name=f"PALM remote output for {software_run.software_run_id}",
                        description="PALM 完成后形成的非空 NetCDF 输出。",
                        artifact_type="palm_output",
                        remote_path=remote_dir,
                        remote_file_path=output_file,
                        metadata={
                            "output_count": palm_info.get("output_count", 0),
                            "output_files": output_files,
                        },
                    )
            register_software_run_log_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                workflow_step_id=workflow_step_id,
                software_name="PALM",
                remote_paths=list(palm_info.get("log_paths") or []),
            )
        updated_run = get_software_run(
            project_id, conversation_id, simulation_case_id, software_run.software_run_id
        ) or updated_run
        collection: dict[str, object] | None = None
        if auto_collect_outputs:
            try:
                collect_raw = _handle_collect_palm_outputs.entrypoint(
                    project_id=project_id,
                    conversation_id=conversation_id,
                    simulation_case_id=simulation_case_id,
                    software_run_id=software_run.software_run_id,
                    run_index=trial_index,
                    delete_remote_after_collect=delete_remote_after_collect,
                )
                collection = json.loads(collect_raw)
                if collection.get("status") != "ok":
                    warn(
                        "PALM 已完成，但自动收集输出失败: "
                        f"{collection.get('error') or collection}"
                    )
                else:
                    updated_run = get_software_run(
                        project_id,
                        conversation_id,
                        simulation_case_id,
                        software_run.software_run_id,
                    ) or updated_run
            except Exception as exc:
                collection = {"status": "error", "error": str(exc)}
                warn(f"PALM 已完成，但自动收集输出异常: {exc}")

        response = {
            "status": "succeeded",
            "software_run_id": software_run.software_run_id,
            "software_run": updated_run.to_dict(),
            "internal_run_index": trial_index,
            "output_count": palm_info.get("output_count", 0),
            "output_files": palm_info.get("output_files", []),
            "key_vars_found": palm_info.get("key_vars_found", []),
            "trial_archive": palm_info.get("trial_archive", ""),
            "message": result.message,
        }
        if collection is not None:
            response["collection"] = collection
            response["collection_status"] = collection.get("status", "")
        return json.dumps(response, ensure_ascii=False)
    else:
        palm_info = (result.data or {}).get("palm", {})
        remote_dir = str(palm_info.get("remote_run_dir") or "")
        log_paths = list(palm_info.get("log_paths") or [])
        provider_status = str(palm_info.get("status") or "")
        process_id = str(palm_info.get("process_id") or "")
        if provider_status == "timeout" and remote_dir and process_id:
            updated_run = update_software_run(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                lifecycle_status="running",
                metadata={
                    "internal_run_index": trial_index,
                    "config_dir": resolved_config_dir,
                    "remote_status": "timeout_local_polling",
                    "remote_run_dir": remote_dir,
                    "process_id": process_id,
                    "last_poll_message": result.message,
                    "log_paths": log_paths,
                },
            ) or software_run
            register_software_run_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                ref_type="remote_run_directory",
                provider="ssh",
                external_id=software_run.software_run_id,
                uri=remote_dir,
                description="本地轮询超时但仍需继续监控的 PALM 远程运行目录。",
            )
            register_software_run_log_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                workflow_step_id=workflow_step_id,
                software_name="PALM",
                remote_paths=log_paths,
            )
            return json.dumps({
                "status": "running",
                "software_run_id": software_run.software_run_id,
                "software_run": updated_run.to_dict(),
                "internal_run_index": trial_index,
                "palm": palm_info,
                "message": (
                    "本地轮询已超时，但远程 PALM 进程可能仍在运行；"
                    "请继续调用 check_palm_job 恢复监控。"
                ),
            }, ensure_ascii=False)
        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            lifecycle_status="failed",
            metadata={
                "internal_run_index": trial_index,
                "config_dir": resolved_config_dir,
                "failure_reason": result.message,
                "failure_stage": "provider_or_output_validation",
                "remote_run_dir": remote_dir,
                "process_id": process_id,
            },
        ) or software_run
        if remote_dir:
            register_software_run_external_ref(
                project_id,
                conversation_id,
                simulation_case_id,
                software_run.software_run_id,
                ref_type="remote_run_directory",
                provider="ssh",
                external_id=software_run.software_run_id,
                uri=remote_dir,
                description="失败的 PALM 独立远程运行目录。",
            )
        register_software_run_log_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run.software_run_id,
            workflow_step_id=workflow_step_id,
            software_name="PALM",
            remote_paths=log_paths,
        )
        return json.dumps({
            "status": "failed",
            "software_run_id": software_run.software_run_id,
            "software_run": updated_run.to_dict(),
            "internal_run_index": trial_index,
            "error": result.message,
            "palm": palm_info,
        }, ensure_ascii=False)


# ── 工具 4. 监控 PALM 作业 ─────────────────────────────────────────

CHECK_PALM_JOB_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "software_run_id": {"type": "string", "description": "SoftwareRun ID"},
        "run_index": {"type": "integer", "description": "内部远程运行编号，可选"},
    },
    "required": ["project_id", "conversation_id", "simulation_case_id", "software_run_id"],
}


@tool(name="check_palm_job", show_result=True)
@log_tool("检查 PALM 作业状态")
def _handle_check_palm_job(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    run_index: int = 0,
) -> str:
    """检查远程服务器上 PALM SoftwareRun 的运行状态。

    检查 PALM 进程存活、输出文件数、RUN_CONTROL 进度。
    """
    # info("[tool calling]: check_palm_job")
    software_run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if software_run is None:
        return json.dumps({"status": "failed", "error": f"SoftwareRun 不存在: {software_run_id}"}, ensure_ascii=False)
    try:
        trial_index = run_index or internal_run_index(software_run)
    except Exception as exc:
        return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)
    try:
        exe, env = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    expected_run_dir = (
        f"{env['palm_jobs_dir'].rstrip('/')}/{software_run_id}"
    )
    check_dir = str(
        software_run.metadata.get("remote_run_dir") or expected_run_dir
    )
    process_id = str(software_run.metadata.get("process_id") or "").strip()

    # 检查 NC 输出文件
    _, nc_out, _ = exe.execute(
        f"find {shlex.quote(check_dir)} -name '*.nc' -type f "
        "2>/dev/null | wc -l"
    )
    nc_count = int(nc_out.strip()) if nc_out.strip().isdigit() else 0

    # 检查进程
    if process_id:
        _, proc_out, _ = exe.execute(
            f"kill -0 {shlex.quote(process_id)} 2>/dev/null "
            "&& echo running || echo 'not running'"
        )
        is_running = "not running" not in proc_out
    else:
        is_running = False
    if not is_running:
        _, found_proc, _ = exe.execute(
            "ps -eo pid=,etime=,cmd= 2>/dev/null | "
            f"grep -F {shlex.quote(software_run_id)} | "
            "grep -E 'palmrun|mpirun|palm' | grep -v grep | head -1"
        )
        if found_proc.strip():
            is_running = True
            process_id = found_proc.strip().split(None, 1)[0]

    # 读取 RUN_CONTROL 进度
    runctl_tail = ""
    _, rctl, _ = exe.execute(
        f"find {shlex.quote(f'{check_dir}/MONITORING')} -maxdepth 1 "
        f"-type f -name {shlex.quote(f'{software_run_id}_rc*')} "
        "-exec tail -20 {} \\; 2>/dev/null | tail -20"
    )
    if rctl.strip() and "no runctl" not in rctl.lower():
        runctl_tail = rctl[-3000:]

    # 检查 PALM 标准输出
    stdout_tail = ""
    _, so, _ = exe.execute(
        f"tail -20 {shlex.quote(f'{check_dir}/MONITORING/wpagent_palmrun.log')} "
        "2>/dev/null || echo 'no log'"
    )
    if so.strip() and "no log" not in so.lower():
        stdout_tail = so[-2000:]

    crash_signatures = []
    combined_log = (runctl_tail + " " + stdout_tail).lower()
    crash_kw = [
        "+++ palmrun crashed",
        "fatal error",
        "mpi_abort",
        "segmentation fault",
        "floating point exception",
        "terminated abnormally",
    ]
    for kw in crash_kw:
        if kw.lower() in combined_log:
            crash_signatures.append(kw)

    if crash_signatures:
        status = "crashed"
    elif nc_count > 0:
        status = "running_with_output" if is_running else "completed"
    elif is_running:
        status = "running"
    elif (
        software_run.metadata.get("remote_cleanup_status") == "deleted"
        and software_run.metadata.get("output_artifact_id")
    ):
        status = "collected"
    else:
        status = "no_output"

    hints = {
        "running": "PALM 正在运行，尚无 .nc 输出，请稍后再查",
        "running_with_output": "PALM 正在运行，部分 .nc 已产出",
        "completed": "PALM 已完成，可以下载数据进行分析",
        "collected": "PALM 已完成并收集到本地，远程运行目录已经清理",
        "crashed": "PALM 已崩溃，建议查看 RUN_CONTROL 或调用 diagnose_palm_log",
        "no_output": "PALM 进程已结束但没有输出，请加载 recovery-management 诊断",
    }

    lifecycle_status = {
        "running": "running",
        "running_with_output": "running",
        "completed": "completed",
        "collected": "completed",
        "crashed": "failed",
        "no_output": "failed",
    }.get(status, software_run.lifecycle_status)
    preserved_output_count = int(software_run.metadata.get("output_count") or 0)
    preserved_output_files = list(software_run.metadata.get("output_files") or [])
    effective_output_count = nc_count or preserved_output_count or len(preserved_output_files)
    update_metadata = {
        "internal_run_index": trial_index,
        "remote_status": status,
        "output_count": effective_output_count,
        "process_running": is_running,
        "crash_signatures": crash_signatures,
        "remote_run_dir": check_dir,
        "process_id": process_id,
    }
    lifecycle_warning = ""
    try:
        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
            lifecycle_status=(
                lifecycle_status
                if lifecycle_status != software_run.lifecycle_status
                else None
            ),
            metadata=update_metadata,
        ) or software_run
    except ValueError as exc:
        lifecycle_warning = str(exc)
        update_metadata["lifecycle_update_warning"] = lifecycle_warning
        updated_run = update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
            metadata=update_metadata,
        ) or software_run

    return json.dumps({
        "status": status,
        "software_run_id": software_run_id,
        "software_run": updated_run.to_dict(),
        "internal_run_index": trial_index,
        "output_count": effective_output_count,
        "process_running": is_running,
        "crash_signatures": crash_signatures if crash_signatures else None,
        "runctl_tail": runctl_tail if runctl_tail else None,
        "stdout_tail": stdout_tail if stdout_tail else None,
        "hint": hints.get(status, ""),
        "lifecycle_warning": lifecycle_warning or None,
    }, ensure_ascii=False)


# ── 工具 5. 收集 PALM SoftwareRun 输出 ───────────────────────────

COLLECT_PALM_OUTPUTS_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "software_run_id": {"type": "string", "description": "SoftwareRun ID"},
        "local_dir": {"type": "string", "description": "本地保存目录（可选）"},
        "run_index": {"type": "integer", "description": "内部远程运行编号，可选"},
        "delete_remote_after_collect": {
            "type": "boolean",
            "description": "本地下载并登记 Artifact 成功后是否删除本次远程 SoftwareRun 目录，默认 true",
        },
    },
    "required": ["project_id", "conversation_id", "simulation_case_id", "software_run_id"],
}


@tool(name="collect_palm_outputs", show_result=True)
@log_tool("收集 PALM 输出")
def _handle_collect_palm_outputs(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    software_run_id: str,
    local_dir: str = "",
    run_index: int = 0,
    delete_remote_after_collect: bool = True,
) -> str:
    """将 PALM SoftwareRun 对应的远程输出目录下载到本地并登记 Artifact。使用 tar 单连接传输。"""
    # info("[tool calling]: collect_palm_outputs")
    software_run = get_software_run(project_id, conversation_id, simulation_case_id, software_run_id)
    if software_run is None:
        return json.dumps({"status": "failed", "error": f"SoftwareRun 不存在: {software_run_id}"}, ensure_ascii=False)
    try:
        trial_index = run_index or internal_run_index(software_run)
    except Exception as exc:
        return json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False)
    try:
        exe, env = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    expected_remote_run = (
        f"{env['palm_jobs_dir'].rstrip('/')}/{software_run_id}"
    )
    remote_trial = str(
        software_run.metadata.get("remote_run_dir") or expected_remote_run
    )
    remote_trial_q = shlex.quote(remote_trial)
    ec, out, _ = exe.execute(
        f"test -d {remote_trial_q} && echo OK || echo MISSING"
    )
    if "MISSING" in out:
        return json.dumps({
            "status": "failed",
            "error": f"远程 PALM SoftwareRun 目录不存在: {remote_trial}",
            "hint": "检查 SoftwareRun.metadata.remote_run_dir 和 ExternalRef。",
        }, ensure_ascii=False)

    remote_archive = f"{remote_trial.rstrip('/')}_wpagent_collect.tar.gz"
    exe.execute(f"rm -f {shlex.quote(remote_archive)} 2>/dev/null")

    # 统计远程文件。先清理上一次中断留下的临时包，避免文件数误判。
    ec, fcount_out, _ = exe.execute(
        f"find {remote_trial_q} -type f 2>/dev/null | wc -l"
    )
    total_remote = int(fcount_out.strip()) if fcount_out.strip().isdigit() else 0
    if total_remote == 0:
        return json.dumps({"status": "failed", "error": "远程 PALM SoftwareRun 目录为空"})

    from pathlib import Path as _Path
    default_local_base = default_software_run_artifact_dir(
        project_id,
        conversation_id,
        simulation_case_id,
        software_run_id,
    )
    if local_dir:
        requested_local_base = _Path(local_dir)
        if requested_local_base.is_absolute():
            local_base = requested_local_base
        else:
            normalized_local_dir = str(requested_local_base).replace("\\", "/")
            if normalized_local_dir.startswith("data/"):
                local_base = _V4_ROOT / requested_local_base
            elif normalized_local_dir.startswith("runs/"):
                local_base = default_local_base.parent.parent / requested_local_base
            else:
                local_base = default_local_base / requested_local_base
    else:
        local_base = default_local_base
    local_trial = (
        local_base
        if local_base.name.lower() == "palm_output"
        else local_base / "palm_output"
    )
    import shutil as _shutil
    from app.common.artifact import _filesystem_path

    _fs_trial = _filesystem_path(local_trial)
    if _fs_trial.exists():
        _shutil.rmtree(_fs_trial)
    _fs_trial.mkdir(parents=True, exist_ok=True)

    local_archive = local_trial.parent / f"{software_run_id}_palm_output.tar.gz"
    _fs_archive = _filesystem_path(local_archive)

    try:
        info(f"[DOWNLOAD] source=PALM phase=archive files={total_remote}")
        ec, tar_out, tar_err = exe.execute(
            f"cd {shlex.quote(remote_trial)} && "
            "tar -czf "
            f"{shlex.quote(remote_archive)} . 2>&1",
            timeout=3600,
        )
        if ec != 0:
            return json.dumps({"status": "failed", "error": f"远程打包失败: {tar_err or tar_out}"}, ensure_ascii=False)

        info("[DOWNLOAD] source=PALM phase=transfer")
        last_reported = {"percent": -10.0}

        def _report_download_progress(transferred: int, total: int) -> None:
            percent = (transferred / total * 100.0) if total else 0.0
            if percent < 100.0 and percent - last_reported["percent"] < 5.0:
                return
            width = 20
            filled = int(round(width * min(100.0, percent) / 100.0))
            bar = "#" * filled + "-" * (width - filled)
            info(
                f"[DOWNLOAD] source=PALM [{bar}] {percent:.1f}% "
                f"bytes={transferred}/{total}"
            )
            last_reported["percent"] = percent

        ok = exe.download_file(
            remote_archive,
            _fs_archive,
            progress_callback=_report_download_progress,
        )
        if not ok:
            return json.dumps({"status": "failed", "error": "下载 PALM 压缩包失败"}, ensure_ascii=False)

        import tarfile
        info("[DOWNLOAD] source=PALM phase=extract")
        with tarfile.open(_fs_archive, "r:gz") as tar:
            for member in tar.getmembers():
                if not member.isfile():
                    continue
                safe_name = member.name.replace("\\", "/").lstrip("./")
                safe_name = safe_name.replace(":", "_").replace("?", "_").replace("*", "_")
                if not safe_name or safe_name.startswith("../") or "/../" in safe_name:
                    continue
                target = _fs_trial / safe_name
                target.parent.mkdir(parents=True, exist_ok=True)
                source = tar.extractfile(member)
                if source is None:
                    continue
                with source, target.open("wb") as target_file:
                    _shutil.copyfileobj(source, target_file, length=1024 * 1024)

        exe.execute(f"rm -f {remote_archive} 2>/dev/null")

        downloaded = sorted(
            str(p.relative_to(_fs_trial)) for p in _fs_trial.rglob("*") if p.is_file()
        )
        if len(downloaded) != total_remote:
            return json.dumps({
                "status": "failed",
                "error": (
                    f"PALM 下载文件数不一致: remote={total_remote}, "
                    f"local={len(downloaded)}"
                ),
            }, ensure_ascii=False)

        netcdf_files = sorted((_fs_trial / "OUTPUT").glob("*.nc"))
        if not netcdf_files:
            return json.dumps({
                "status": "failed",
                "error": "PALM 本地归档缺少 OUTPUT/*.nc",
            }, ensure_ascii=False)
        invalid_netcdf: list[str] = []
        try:
            from netCDF4 import Dataset as _Dataset

            for netcdf_file in netcdf_files:
                try:
                    with _Dataset(netcdf_file):
                        pass
                except Exception as exc:
                    invalid_netcdf.append(f"{netcdf_file.name}: {exc}")
        except ImportError as exc:
            invalid_netcdf.append(f"缺少 netCDF4，无法验收下载结果: {exc}")
        if invalid_netcdf:
            return json.dumps({
                "status": "failed",
                "error": "PALM 下载后的 NetCDF 可读性检查失败",
                "details": invalid_netcdf,
            }, ensure_ascii=False)

        summary = {
            "status": "ok",
            "software_run_id": software_run_id,
            "internal_run_index": trial_index,
            "local_output_dir": str(local_trial),
            "total_remote": total_remote,
            "downloaded": len(downloaded),
            "netcdf_count": len(netcdf_files),
            "files": downloaded[:50],
        }
        artifact = register_software_run_output_artifact(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
            workflow_step_id=software_run.workflow_step_id,
            name=f"PALM output for {software_run_id}",
            description="PALM NetCDF 输出、日志和运行控制文件本地归档。",
            artifact_type="palm_output",
            local_path=str(local_trial),
            remote_path=remote_trial,
            metadata={
                "internal_run_index": trial_index,
                "total_remote": total_remote,
                "downloaded": len(downloaded),
                "files_preview": downloaded[:50],
            },
        )
        summary["artifact_id"] = artifact.artifact_id

        remote_cleanup_status = "not_requested"
        remote_cleanup_error = ""
        safe_remote_trial = remote_trial == expected_remote_run
        if delete_remote_after_collect:
            if downloaded and artifact.artifact_id and safe_remote_trial:
                cleanup_ec, _, cleanup_err = exe.execute(
                    f"rm -rf {remote_trial_q} 2>/dev/null"
                )
                if cleanup_ec == 0:
                    remote_cleanup_status = "deleted"
                else:
                    remote_cleanup_status = "failed"
                    remote_cleanup_error = cleanup_err or "remote cleanup command failed"
            elif not safe_remote_trial:
                remote_cleanup_status = "blocked"
                remote_cleanup_error = f"refuse to delete unexpected remote path: {remote_trial}"
            else:
                remote_cleanup_status = "skipped"
                remote_cleanup_error = "downloaded file list or artifact_id is empty"

        update_software_run(
            project_id,
            conversation_id,
            simulation_case_id,
            software_run_id,
            metadata={
                "output_artifact_id": artifact.artifact_id,
                "local_output_dir": str(local_trial),
                "remote_run_dir": remote_trial,
                "remote_status": "collected",
                "output_count": len(netcdf_files),
                "process_running": False,
                "remote_cleanup_status": remote_cleanup_status,
                "remote_cleanup_error": remote_cleanup_error,
            },
        )
        summary["remote_cleanup_status"] = remote_cleanup_status
        if remote_cleanup_error:
            summary["remote_cleanup_error"] = remote_cleanup_error
        return json.dumps(summary, ensure_ascii=False)

    except Exception as e:
        return json.dumps({"status": "error", "error": f"下载 PALM 数据异常: {e}"}, ensure_ascii=False)
    finally:
        try:
            exe.execute(f"rm -f {shlex.quote(remote_archive)} 2>/dev/null")
        except Exception:
            pass
        if local_archive.exists():
            local_archive.unlink()


# ── 工具 6. 检查 PALM 输出 ──────────────────────────────────────


def _netcdf_variable_quality(file_path: Path, variables: set[str]) -> dict[str, dict[str, object]]:
    """按 NetCDF 掩码统计变量质量，避免把 _FillValue 当成真实有效值。"""
    import numpy as np
    from netCDF4 import Dataset

    quality: dict[str, dict[str, object]] = {}
    with Dataset(file_path) as ds:
        for var_name in variables:
            matched_name = ""
            for candidate in ds.variables:
                candidate_name = str(candidate).lower().strip()
                if candidate_name == var_name.lower().strip():
                    matched_name = str(candidate)
                    break
            if not matched_name:
                continue
            var = ds.variables[matched_name]
            values = np.ma.array(var[:])
            mask = np.ma.getmaskarray(values)
            valid = ~mask
            filled = values.filled(np.nan)
            finite = np.isfinite(filled) & valid
            finite_count = int(np.sum(finite))
            total_count = int(values.size)
            has_inf = bool(np.any(np.isinf(filled)))
            level_count = 0
            if values.ndim >= 2 and total_count:
                reshaped = finite.reshape((values.shape[0], values.shape[1], -1))
                level_count = int(np.sum(reshaped.sum(axis=(0, 2)) > 0))
            fill_value = getattr(var, "_FillValue", None)
            if hasattr(fill_value, "item"):
                fill_value = fill_value.item()
            quality[matched_name] = {
                "finite_count": finite_count,
                "total_count": total_count,
                "finite_fraction": round(finite_count / total_count, 6)
                if total_count
                else 0.0,
                "valid_level_count": level_count,
                "has_inf": has_inf,
                "fill_value": fill_value,
            }
    return quality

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
    # info("[tool calling]: inspect_palm_output")
    from app.common.artifact import _filesystem_path

    p = Path(file_path)
    fs_p = _filesystem_path(p)
    if not fs_p.exists():
        return json.dumps({"status": "failed", "error": f"文件不存在: {file_path}"})

    try:
        import xarray as xr
        ds = xr.open_dataset(str(fs_p))
        info_dict = {
            "status": "ok",
            "file": p.name,
            "size_bytes": fs_p.stat().st_size,
            "size_readable": _fmt_size(fs_p.stat().st_size),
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

        # PALM 会用 NaN 或 FillValue 表示地形遮罩和无效格点；统计时必须尊重 NetCDF 掩码。
        corrupt = 0
        quality = _netcdf_variable_quality(fs_p, key_vars & set(ds.data_vars))
        for item in quality.values():
            if int(item.get("finite_count", 0)) == 0 or bool(item.get("has_inf")):
                corrupt += 1
        info_dict["corrupt_variables"] = corrupt if corrupt > 0 else None
        info_dict["quality"] = quality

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

    检查期望变量是否存在、是否有有效值。PALM 地形遮罩和 FillValue
    可能解码为 NaN，不能把少量或局地 NaN 直接判定为损坏。
    """
    # info("[tool calling]: validate_palm_output")
    from app.common.artifact import _filesystem_path

    p = Path(file_path)
    fs_p = _filesystem_path(p)
    if not fs_p.exists():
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
        ds = xr.open_dataset(str(fs_p))

        found = set(str(v).lower().strip() for v in ds.variables)
        missing = sorted(v for v in expected if v.lower() not in found)

        corrupt = 0
        quality = _netcdf_variable_quality(fs_p, expected)
        for var_name in expected:
            matched = False
            for v in quality:
                if str(v).lower().strip() == var_name.lower().strip():
                    item = quality[v]
                    if int(item.get("finite_count", 0)) == 0 or bool(item.get("has_inf")):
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
                "quality": quality,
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
    # info("[tool calling]: validate_palm_era5")
    from app.common.artifact import _filesystem_path

    palm_path = Path(palm_file)
    era5_path = Path(era5_file)
    fs_palm = _filesystem_path(palm_path)
    fs_era5 = _filesystem_path(era5_path)

    errors = []
    if not fs_palm.exists():
        errors.append(f"PALM 文件不存在: {palm_file}")
    if not fs_era5.exists():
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

        ds_palm = xr.open_dataset(str(fs_palm))
        ds_era5 = xr.open_dataset(str(fs_era5))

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
def _handle_download_dem_srtm(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    bbox: str,
    output_dir: str = "",
    resolution: str = "30m",
) -> str:
    """从 AWS Terrain Tiles 下载 SRTM DEM 数据。

    自动获取研究区范围内的 SRTM 瓦片，下载后合并为单一 GeoTIFF。
    默认输出到 palmpy_input_dir_local/dem/dem.tif。
    """
    # info("[tool calling]: download_dem_srtm")
    if not output_dir:
        if project_id and conversation_id and simulation_case_id:
            output_dir = str(_default_case_artifact_dir(project_id, conversation_id, simulation_case_id, "dem"))
        else:
            output_dir = _get_palm_prep_default_dir("local")
            if output_dir:
                output_dir = str(Path(output_dir) / "dem")
    if not output_dir:
        return json.dumps({"status": "failed", "error": "请指定 output_dir 或配置 palmpy_input_dir_local"}, ensure_ascii=False)

    from app.data_sources.registry import fetch_data
    result = fetch_data("srtm", {"bbox": bbox, "resolution": resolution}, output_dir)
    if result.status == "succeeded":
        data = result.data or {}
        output_path = data.get("path") or data.get("output") or str(Path(output_dir) / "dem.tif")
        artifact_id = ""
        if project_id and conversation_id and simulation_case_id:
            artifact_id = _register_palm_data_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                name="SRTM DEM",
                artifact_type="dem",
                locations=[{"kind": "local_file", "path": str(output_path)}],
                source_tool="download_dem_srtm",
                metadata={"bbox": bbox, "resolution": resolution, **data},
            )
        return json.dumps({"status": "succeeded", "artifact_id": artifact_id, **data}, ensure_ascii=False)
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
def _handle_download_landuse_esri(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    bbox: str,
    output_dir: str = "",
    year: int = 2024,
) -> str:
    """下载 ESRI Sentinel-2 10m 土地覆盖数据。

    从 ArcGIS ImageServer 获取指定范围和年份的土地利用分类 GeoTIFF。
    默认输出到 palmpy_input_dir_local/landuse/landuse.tif。
    """
    # info("[tool calling]: download_landuse_esri")
    if not output_dir:
        if project_id and conversation_id and simulation_case_id:
            output_dir = str(_default_case_artifact_dir(project_id, conversation_id, simulation_case_id, "landuse"))
        else:
            output_dir = _get_palm_prep_default_dir("local")
            if output_dir:
                output_dir = str(Path(output_dir) / "landuse")
    if not output_dir:
        return json.dumps({"status": "failed", "error": "请指定 output_dir 或配置 palmpy_input_dir_local"}, ensure_ascii=False)

    from app.data_sources.registry import fetch_data
    result = fetch_data("esri", {"bbox": bbox, "year": year}, output_dir)
    if result.status == "succeeded":
        data = result.data or {}
        output_path = data.get("path") or data.get("output") or str(Path(output_dir) / "landuse.tif")
        artifact_id = ""
        if project_id and conversation_id and simulation_case_id:
            artifact_id = _register_palm_data_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                name="ESRI landuse",
                artifact_type="landuse",
                locations=[{"kind": "local_file", "path": str(output_path)}],
                source_tool="download_landuse_esri",
                metadata={"bbox": bbox, "year": year, **data},
            )
        return json.dumps({"status": "succeeded", "artifact_id": artifact_id, **data}, ensure_ascii=False)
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
def _handle_download_building_osm(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    bbox: str,
    output_dir: str = "",
) -> str:
    """从 Overpass API 下载 OSM 建筑物矢量数据。

    获取研究区范围内带 building 标签的 OSM 要素，输出为 GeoJSON。
    默认输出到 palmpy_input_dir_local/buildings/buildings.geojson。
    """
    # info("[tool calling]: download_building_osm")
    if not output_dir:
        if project_id and conversation_id and simulation_case_id:
            output_dir = str(_default_case_artifact_dir(project_id, conversation_id, simulation_case_id, "buildings"))
        else:
            output_dir = _get_palm_prep_default_dir("local")
            if output_dir:
                output_dir = str(Path(output_dir) / "buildings")
    if not output_dir:
        return json.dumps({"status": "failed", "error": "请指定 output_dir 或配置 palmpy_input_dir_local"}, ensure_ascii=False)

    from app.data_sources.registry import fetch_data
    result = fetch_data("osm", {"bbox": bbox}, output_dir)
    if result.status == "succeeded":
        data = result.data or {}
        output_path = (
            data.get("path")
            or data.get("output")
            or str(Path(output_dir) / "buildings.geojson")
        )
        artifact_id = ""
        if project_id and conversation_id and simulation_case_id:
            artifact_id = _register_palm_data_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                name="OSM buildings",
                artifact_type="building",
                locations=[{"kind": "local_file", "path": str(output_path)}],
                source_tool="download_building_osm",
                metadata={"bbox": bbox, **data},
            )
        return json.dumps({"status": "succeeded", "artifact_id": artifact_id, **data}, ensure_ascii=False)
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
        "target_crs": {
            "type": "string",
            "description": (
                "目标 CRS。PALMPY 默认使用 auto_utm，根据 bbox 中心自动选择当地 "
                "WGS84 UTM 分区；不要固定写 EPSG:32648 或 EPSG:4326。"
            ),
        },
        "target_resolution_m": {
            "type": "number",
            "description": "目标栅格分辨率（米）；0 表示保留接近原始分辨率。",
        },
        "resampling": {
            "type": "string",
            "enum": ["nearest", "bilinear", "cubic"],
            "description": "DEM 使用 bilinear；土地利用分类栅格使用 nearest。",
        },
        "target_bounds": {
            "type": "string",
            "description": (
                "可选。目标投影坐标边界，格式 left,bottom,right,top。"
                "PALMPY 静态输入需要精确网格时使用，坐标单位必须与 target_crs 一致。"
            ),
        },
        "target_width": {
            "type": "integer",
            "description": "可选。和 target_bounds 配合使用，强制输出栅格宽度。",
        },
        "target_height": {
            "type": "integer",
            "description": "可选。和 target_bounds 配合使用，强制输出栅格高度。",
        },
    },
    "required": ["input_path", "output_dir", "clip_bbox"],
}


@tool(name="clip_raster", show_result=True)
@log_tool("裁剪栅格")
def _handle_clip_raster(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    input_path: str,
    output_dir: str,
    clip_bbox: str,
    target_crs: str = "auto_utm",
    target_resolution_m: float = 0.0,
    resampling: str = "bilinear",
    target_bounds: str = "",
    target_width: int = 0,
    target_height: int = 0,
) -> str:
    """按指定范围裁剪栅格并真正重投影到目标 CRS。

    PALMPY 默认 target_crs=auto_utm，会根据 bbox 中心自动选择当地 UTM。
    DEM 使用 bilinear，土地利用分类栅格必须使用 nearest。
    """
    # info("[tool calling]: clip_raster")
    from app.functions.provider_palm_prep import clip_raster as _fn
    result = _fn(
        input_path=input_path,
        output_dir=output_dir,
        clip_bbox=clip_bbox,
        target_crs=target_crs,
        target_resolution_m=target_resolution_m,
        resampling=resampling,
        target_bounds=target_bounds,
        target_width=target_width,
        target_height=target_height,
    )
    if result.status == "succeeded":
        data = result.data or {}
        artifact_id = ""
        if project_id and conversation_id and simulation_case_id:
            artifact_id = _register_palm_data_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                name="Reprojected raster",
                artifact_type="gis_raster",
                locations=[{
                    "kind": "local_file",
                    "path": str(data.get("output") or output_dir),
                }],
                source_tool="clip_raster",
                metadata={
                    "input_path": input_path,
                    "clip_bbox": clip_bbox,
                    "requested_target_crs": target_crs,
                    "target_bounds": target_bounds,
                    "target_width": target_width,
                    "target_height": target_height,
                    **data,
                },
            )
        return json.dumps({"status": "succeeded", "artifact_id": artifact_id, **data}, ensure_ascii=False)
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
            "description": (
                "目标坐标系。默认 auto_utm，根据数据中心自动选择当地 UTM；"
                "例如成都为 EPSG:32648，北京为 EPSG:32650。"
            ),
        },
        "output_format": {
            "type": "string",
            "description": (
                "输出格式。默认 geojson；用于 PALMPY 建筑输入时必须设置为 shapefile。"
            ),
            "enum": ["geojson", "shapefile"],
        },
    },
    "required": ["input_path", "output_dir"],
}


@tool(name="reproject_vector", show_result=True)
@log_tool("重投影矢量")
def _handle_reproject_vector(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    input_path: str,
    output_dir: str,
    target_crs: str = "auto_utm",
    output_format: str = "geojson",
) -> str:
    """对矢量文件执行坐标重投影。

    将建筑物等矢量数据从原始 CRS 转换到目标 CRS（如 PALM 模拟使用的投影）。
    """
    # info("[tool calling]: reproject_vector")
    from app.functions.provider_palm_prep import reproject_vector as _fn
    result = _fn(
        input_path=input_path,
        output_dir=output_dir,
        target_crs=target_crs,
        output_format=output_format,
    )
    if result.status == "succeeded":
        data = result.data or {}
        artifact_id = ""
        if project_id and conversation_id and simulation_case_id:
            artifact_id = _register_palm_data_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                name="Reprojected vector",
                artifact_type="gis_vector",
                locations=[{
                    "kind": "local_file",
                    "path": str(data.get("output") or output_dir),
                }],
                source_tool="reproject_vector",
                metadata={"input_path": input_path, "target_crs": target_crs, **data},
            )
        return json.dumps({"status": "succeeded", "artifact_id": artifact_id, **data}, ensure_ascii=False)
    return json.dumps({"status": "failed", "error": result.message}, ensure_ascii=False)


# ── 工具 14. 上传 PALM 数据到远程 ─────────────────────────────────

UPLOAD_PALM_DATA_SCHEMA = {
    "type": "object",
    "properties": {
        "config_version_id": {
            "type": "string",
            "description": (
                "已经通过 validate_palm_config 并处于 active 状态的 "
                "palmpy_config ConfigVersion ID。工具只上传该版本空间契约中的 GIS 文件。"
            ),
        },
    },
    "required": ["config_version_id"],
}


@tool(name="upload_palm_data", show_result=True)
@log_tool("上传 PALM 数据")
def _handle_upload_palm_data(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    workflow_step_id: str,
    config_version_id: str,
) -> str:
    """上传一个已校验并激活的 PALMPY ConfigVersion 所绑定的 GIS 输入。

    工具从 ConfigVersion 的 spatial_contract 读取真实本地文件，先在项目目录内
    创建可追踪的上传快照，再传输到配置指定的远程输入目录。
    """
    config_version = get_config_version(
        project_id,
        conversation_id,
        simulation_case_id,
        config_version_id,
    )
    if config_version is None:
        return json.dumps({
            "status": "failed",
            "error": f"ConfigVersion 不存在: {config_version_id}",
        }, ensure_ascii=False)
    if config_version.config_type != "palmpy_config":
        return json.dumps({
            "status": "failed",
            "error": "upload_palm_data 只接受 palmpy_config ConfigVersion。",
        }, ensure_ascii=False)
    if config_version.lifecycle_status != "active":
        return json.dumps({
            "status": "rejected",
            "error": (
                f"ConfigVersion {config_version_id} 当前状态为 "
                f"{config_version.lifecycle_status}；必须先通过 validate_palm_config。"
            ),
        }, ensure_ascii=False)

    spatial_contract = dict(
        (config_version.metadata or {}).get("spatial_contract") or {}
    )
    input_paths = dict(spatial_contract.get("input_paths") or {})
    input_files = dict(spatial_contract.get("input_files") or {})
    remote_dir = str(spatial_contract.get("remote_input_dir") or "").strip()
    if not remote_dir:
        remote_dir = _get_palm_prep_dirs().get("remote", "")
    if not remote_dir:
        return json.dumps({
            "status": "failed",
            "error": "ConfigVersion 未记录 remote_input_dir，user_config.yaml 也未配置该路径。",
        }, ensure_ascii=False)

    import shutil as _shutil

    staging_dir = StateManager._resolve(
        project_id,
        "conversations",
        conversation_id,
        "simulation_cases",
        simulation_case_id,
        "artifacts",
        "palmpy_upload_inputs",
        config_version_id,
    )
    if staging_dir.exists():
        _shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    staged_files: list[str] = []
    source_paths: list[str] = []
    staged_destinations: dict[str, str] = {}
    for input_name, raw_source in input_paths.items():
        source_value = str(raw_source or "").strip()
        if not source_value:
            continue
        source_path = Path(source_value)
        if not source_path.is_file():
            return json.dumps({
                "status": "failed",
                "error": f"{input_name} 本地输入不存在: {source_path}",
            }, ensure_ascii=False)
        configured_name = str(input_files.get(input_name) or source_path.name).strip()
        relative_path = Path(configured_name.replace("\\", "/"))
        if relative_path.is_absolute() or ".." in relative_path.parts:
            return json.dumps({
                "status": "failed",
                "error": f"{input_name} 远程文件名不是安全相对路径: {configured_name}",
            }, ensure_ascii=False)
        destination_key = str(relative_path).replace("\\", "/")
        if destination_key in staged_destinations:
            return json.dumps({
                "status": "failed",
                "error": (
                    f"{input_name} 与 {staged_destinations[destination_key]} "
                    f"使用了相同的远程文件名: {destination_key}"
                ),
            }, ensure_ascii=False)
        staged_destinations[destination_key] = input_name
        destination = staging_dir / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        if input_name == "buildings" and source_path.suffix.lower() == ".shp":
            if destination.suffix.lower() != ".shp":
                return json.dumps({
                    "status": "failed",
                    "error": (
                        "PALMPY 建筑 shapefile 上传时不能改成其它后缀: "
                        f"{destination.name}"
                    ),
                }, ensure_ascii=False)
            missing_sidecars = [
                str(source_path.with_suffix(suffix))
                for suffix in (".dbf", ".shx", ".prj")
                if not source_path.with_suffix(suffix).is_file()
            ]
            if missing_sidecars:
                return json.dumps({
                    "status": "failed",
                    "error": (
                        "PALMPY 建筑 shapefile 缺少配套文件: "
                        + ", ".join(missing_sidecars)
                    ),
                }, ensure_ascii=False)
        _shutil.copy2(source_path, destination)
        staged_files.append(str(relative_path).replace("\\", "/"))
        source_paths.append(str(source_path))

        if source_path.suffix.lower() == ".shp":
            for sidecar in source_path.parent.glob(f"{source_path.stem}.*"):
                if not sidecar.is_file() or sidecar == source_path:
                    continue
                sidecar_destination = destination.with_suffix(sidecar.suffix)
                _shutil.copy2(sidecar, sidecar_destination)
                staged_files.append(
                    str(sidecar_destination.relative_to(staging_dir)).replace("\\", "/")
                )

    if not staged_files:
        return json.dumps({
            "status": "failed",
            "error": "ConfigVersion 的 spatial_contract 中没有可上传的 GIS 文件。",
        }, ensure_ascii=False)

    from app.functions.provider_palm_prep import upload_palm_data as _fn
    result = _fn(local_dir=str(staging_dir), remote_dir=remote_dir)
    if result.status == "succeeded":
        data = result.data or {}
        if int(data.get("remote_file_count", 0) or 0) != len(staged_files):
            return json.dumps({
                "status": "failed",
                "error": "上传后的远程文件数与本次快照不一致。",
                "expected_files": len(staged_files),
                "remote_files": data.get("remote_file_count", 0),
            }, ensure_ascii=False)
        artifact_id = ""
        if project_id and conversation_id and simulation_case_id:
            artifact_id = _register_palm_data_artifact(
                project_id,
                conversation_id,
                simulation_case_id,
                workflow_step_id,
                name="Uploaded PALM input data",
                artifact_type="palm_data_upload",
                locations=[
                    {"kind": "local_directory", "path": str(staging_dir)},
                    {"kind": "remote_directory", "path": remote_dir},
                ],
                source_tool="upload_palm_data",
                metadata={
                    **data,
                    "config_version_id": config_version_id,
                    "source_paths": source_paths,
                    "staged_files": staged_files,
                },
            )
        return json.dumps({
            "status": "succeeded",
            "artifact_id": artifact_id,
            "config_version_id": config_version_id,
            "staged_files": staged_files,
            **data,
        }, ensure_ascii=False)
    return json.dumps({"status": "failed", "error": result.message}, ensure_ascii=False)


_handle_upload_palm_data.parameters = UPLOAD_PALM_DATA_SCHEMA


# ── 内部辅助：读取 PALM 数据准备目录配置 ──────────────────────────

def _get_palm_prep_dirs() -> dict:
    """从 user_config.yaml 读取 palmpy_input_dir_local / remote。"""
    import yaml as _y
    _p = _V4_ROOT / "config" / "user_config.yaml"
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


# ── 工具 15. 列出可用 WRF SoftwareRun 输出 ───────────────────────────


LIST_WRF_OUTPUTS_FOR_WRF4PALM_SCHEMA = {
    "type": "object",
    "properties": {
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "source_simulation_case_id": {
            "type": "string",
            "description": (
                "可选的上游 WRF SimulationCase ID；留空时扫描当前 "
                "Conversation 的全部案例"
            ),
        },
        "source_project_id": {
            "type": "string",
            "description": "可选的上游 WRF Project ID；留空时使用当前 Project",
        },
        "source_conversation_id": {
            "type": "string",
            "description": "可选的上游 WRF Conversation ID；留空时使用当前 Conversation",
        },
    },
    "required": ["project_id", "conversation_id", "simulation_case_id"],
}


@tool(name="list_wrf_outputs_for_wrf4palm", show_result=True)
@log_tool("列出 WRF4PALM 可用 WRF 输出")
def _handle_list_wrf_outputs_for_wrf4palm(
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    source_simulation_case_id: str = "",
    source_project_id: str = "",
    source_conversation_id: str = "",
) -> str:
    """跨 Project、Conversation 或案例列出可供 PALM 使用的 WRF 输出。"""
    # info("[tool calling]: list_wrf_outputs_for_wrf4palm")
    resolved_project_id = source_project_id or project_id
    resolved_conversation_id = source_conversation_id or conversation_id
    wrf_outputs: list[dict] = []
    candidate_case_ids = (
        [source_simulation_case_id]
        if source_simulation_case_id
        else [
            item.simulation_case_id
            for item in list_simulation_cases(
                resolved_project_id,
                resolved_conversation_id,
            )
        ]
    )
    for source_case_id in candidate_case_ids:
        for software_run in list_software_runs(
            resolved_project_id,
            resolved_conversation_id,
            source_case_id,
        ):
            if (
                software_run.software_name.upper() != "WRF"
                or software_run.lifecycle_status != "completed"
            ):
                continue
            for artifact_id in software_run.output_artifact_ids:
                artifact = get_artifact(
                    resolved_project_id,
                    resolved_conversation_id,
                    source_case_id,
                    artifact_id,
                )
                if (
                    artifact is None
                    or artifact.artifact_type != "wrf_output"
                    or artifact.lifecycle_status not in {"available", "verified"}
                ):
                    continue
                wrf_outputs.append({
                    "source_project_id": resolved_project_id,
                    "source_conversation_id": resolved_conversation_id,
                    "source_simulation_case_id": source_case_id,
                    "software_run_id": software_run.software_run_id,
                    "artifact_id": artifact.artifact_id,
                    "artifact_status": artifact.lifecycle_status,
                    "locations": artifact.locations,
                    "wrfout_count": software_run.metadata.get("wrfout_count", 0),
                    "completed_at": software_run.completed_at,
                })

    wrf_outputs.sort(key=lambda item: item.get("completed_at") or "", reverse=True)

    return json.dumps({
        "status": "ok",
        "wrf_outputs": wrf_outputs,
        "total": len(wrf_outputs),
        "current_simulation_case_id": simulation_case_id,
        "hint": (
            "请选择返回结果中的完整 source 作用域、software_run_id 和 "
            "artifact_id，然后调用 prepare_wrf4palm_data；不要切换 Runtime 当前案例。"
        ),
    }, ensure_ascii=False)


# ── 工具 16. 准备 WRF4PALM 输入数据 ──────────────────────────────────


def _wrf_domain_from_name(file_name: str) -> str:
    """从标准 wrfout 文件名中提取 d01、d02 等域编号。"""
    import re

    match = re.match(r"^wrfout_(d\d{2})_", Path(file_name).name, re.IGNORECASE)
    return match.group(1).lower() if match else ""


def _choose_wrf_domain(file_names: list[str], requested: str = "auto") -> str:
    """为 WRF4PALM 选择唯一 WRF 域，auto 使用编号最大的最内层域。"""
    import re

    available = sorted({
        domain
        for file_name in file_names
        if (domain := _wrf_domain_from_name(file_name))
    })
    if not available:
        return ""

    normalized = str(requested or "auto").strip().lower()
    if normalized == "auto":
        return max(available, key=lambda item: int(item[1:]))
    if not re.fullmatch(r"d\d{2}", normalized):
        raise ValueError("wrf_domain 必须为 auto 或 d01、d02 等标准域编号")
    if normalized not in available:
        raise ValueError(
            f"请求的 WRF 域 {normalized} 不存在，可用域为: "
            + ", ".join(available)
        )
    return normalized


# 按完整生命周期作用域解析并校验唯一的上游 WRF 输出。
def _resolve_wrf4palm_source(
    wrf_project_id: str,
    wrf_conversation_id: str,
    wrf_simulation_case_id: str,
    wrf_software_run_id: str,
    wrf_artifact_id: str,
):
    """Return the exact completed WRF SoftwareRun and its selected Artifact."""
    wrf_run = get_software_run(
        wrf_project_id,
        wrf_conversation_id,
        wrf_simulation_case_id,
        wrf_software_run_id,
    )
    if wrf_run is None:
        raise ValueError(f"WRF SoftwareRun 不存在: {wrf_software_run_id}")
    if wrf_run.software_name.upper() != "WRF":
        raise ValueError(f"SoftwareRun 不是 WRF: {wrf_software_run_id}")
    if wrf_run.lifecycle_status != "completed":
        raise ValueError(
            "只有 completed 的 WRF SoftwareRun 可以作为 WRF4PALM 输入"
        )
    if wrf_artifact_id not in wrf_run.output_artifact_ids:
        raise ValueError(
            f"Artifact {wrf_artifact_id} 不属于 WRF SoftwareRun "
            f"{wrf_software_run_id} 的输出"
        )

    artifact = get_artifact(
        wrf_project_id,
        wrf_conversation_id,
        wrf_simulation_case_id,
        wrf_artifact_id,
    )
    if artifact is None:
        raise ValueError(f"WRF output Artifact 不存在: {wrf_artifact_id}")
    if artifact.artifact_type != "wrf_output":
        raise ValueError(
            f"Artifact {wrf_artifact_id} 类型不是 wrf_output: "
            f"{artifact.artifact_type}"
        )
    if artifact.lifecycle_status not in {"available", "verified"}:
        raise ValueError(
            f"WRF output Artifact 状态不可用: {artifact.lifecycle_status}"
        )
    return wrf_run, artifact

PREPARE_WRF4PALM_DATA_SCHEMA = {
    "type": "object",
    "properties": {
        "wrf_software_run_id": {
            "type": "string",
            "description": "提供输入 wrfout 的 WRF SoftwareRun ID",
        },
        "wrf_project_id": {
            "type": "string",
            "description": "上游 WRF SoftwareRun 所属的 Project ID",
        },
        "wrf_conversation_id": {
            "type": "string",
            "description": "上游 WRF SoftwareRun 所属的 Conversation ID",
        },
        "project_id": {"type": "string", "description": "Project ID"},
        "conversation_id": {"type": "string", "description": "Conversation ID"},
        "simulation_case_id": {"type": "string", "description": "SimulationCase ID"},
        "wrf_simulation_case_id": {
            "type": "string",
            "description": "上游 WRF SoftwareRun 所属的 SimulationCase ID",
        },
        "wrf_artifact_id": {
            "type": "string",
            "description": "上游 WRF SoftwareRun 中选定的 wrf_output Artifact ID",
        },
        "workflow_step_id": {"type": "string", "description": "WorkflowStep ID"},
        "wrf_domain": {
            "type": "string",
            "description": (
                "提供给 WRF4PALM 的单个 WRF 域，如 d04；默认 auto，"
                "自动选择现有输出中编号最大的最内层域"
            ),
        },
    },
    "required": [
        "wrf_software_run_id",
        "wrf_project_id",
        "wrf_conversation_id",
        "wrf_simulation_case_id",
        "wrf_artifact_id",
        "project_id",
        "conversation_id",
        "simulation_case_id",
    ],
}


@tool(name="prepare_wrf4palm_data", show_result=True)
@log_tool("准备 WRF4PALM 输入数据")
def _handle_prepare_wrf4palm_data(
    wrf_software_run_id: str,
    wrf_project_id: str,
    wrf_conversation_id: str,
    project_id: str,
    conversation_id: str,
    simulation_case_id: str,
    wrf_simulation_case_id: str,
    wrf_artifact_id: str,
    workflow_step_id: str = "",
    wrf_domain: str = "auto",
) -> str:
    """从 WRF SoftwareRun 的输出 Artifact 准备 WRF4PALM 输入数据。

    前置条件：先通过 list_wrf_outputs_for_wrf4palm 确认可用的 WRF 输出列表。
    调用后 generate_wrf4palm_config 的 wrf_output_path 应设为 ./wrf_output/。
    """
    # info("[tool calling]: prepare_wrf4palm_data")
    try:
        wrf_run, output_artifact = _resolve_wrf4palm_source(
            wrf_project_id,
            wrf_conversation_id,
            wrf_simulation_case_id,
            wrf_software_run_id,
            wrf_artifact_id,
        )
    except ValueError as exc:
        return json.dumps({
            "status": "failed",
            "error": str(exc),
        }, ensure_ascii=False)
    output_artifacts = [output_artifact]

    try:
        exe, env = _ssh_connect()
    except Exception as e:
        return json.dumps({"status": "failed", "error": f"SSH 连接失败: {e}"}, ensure_ascii=False)

    wrf_output_dir = (
        f"{env['remote_runs_root'].rstrip('/')}/inputs/"
        f"{simulation_case_id}/{wrf_software_run_id}"
    )
    exe.execute(
        f"rm -rf {shlex.quote(wrf_output_dir)} && "
        f"mkdir -p {shlex.quote(wrf_output_dir)}"
    )

    source_location = ""
    transfer_mode = ""
    selected_domain = ""
    local_archive: Path | None = None
    remote_archive = f"{wrf_output_dir}/.wpagent_transfer.tar.gz"

    for artifact in output_artifacts:
        for location in artifact.locations:
            path = str(location.get("path", "") or "")
            if not path or not str(location.get("kind", "")).startswith("remote_"):
                continue
            for candidate in (f"{path}/wrf", path):
                _, names_out, _ = exe.execute(
                    f"find {shlex.quote(candidate)} -maxdepth 1 -type f "
                    "-name 'wrfout_d??_*' -printf '%f\\n' 2>/dev/null"
                )
                names = [
                    line.strip()
                    for line in (names_out or "").splitlines()
                    if line.strip()
                ]
                try:
                    candidate_domain = _choose_wrf_domain(names, wrf_domain)
                except ValueError:
                    continue
                if candidate_domain:
                    pattern = f"wrfout_{candidate_domain}_*"
                    ec, cp_out, cp_err = exe.execute(
                        f"find {shlex.quote(candidate)} -maxdepth 1 -type f "
                        f"-name {shlex.quote(pattern)} "
                        f"-exec cp {{}} {shlex.quote(wrf_output_dir)}/ \\; 2>&1"
                    )
                    if ec != 0:
                        return json.dumps({
                            "status": "failed",
                            "error": f"复制远程 WRF 输出失败: {cp_err or cp_out}",
                        }, ensure_ascii=False)
                    source_location = candidate
                    transfer_mode = "remote_copy"
                    selected_domain = candidate_domain
                    break
            if transfer_mode:
                break
        if transfer_mode:
            break

    if not transfer_mode:
        local_files: list[Path] = []
        for artifact in output_artifacts:
            for location in artifact.locations:
                if not str(location.get("kind", "")).startswith("local_"):
                    continue
                path = Path(str(location.get("path", "") or ""))
                if path.is_file() and path.name.startswith("wrfout"):
                    local_files.append(path)
                elif path.is_dir():
                    local_files.extend(path.rglob("wrfout*"))
        local_files = sorted({
            path.resolve()
            for path in local_files
            if path.is_file() and _wrf_domain_from_name(path.name)
        })
        if not local_files:
            return json.dumps({
                "status": "failed",
                "error": "wrf_output Artifact 的本地和远程位置都没有可用 wrfout 文件",
            }, ensure_ascii=False)

        try:
            selected_domain = _choose_wrf_domain(
                [path.name for path in local_files],
                wrf_domain,
            )
        except ValueError as exc:
            return json.dumps({
                "status": "failed",
                "error": str(exc),
            }, ensure_ascii=False)
        local_files = [
            path
            for path in local_files
            if _wrf_domain_from_name(path.name) == selected_domain
        ]

        import tarfile
        transfer_dir = default_software_run_artifact_dir(
            project_id,
            conversation_id,
            simulation_case_id,
            wrf_software_run_id,
        ) / "transfers"
        transfer_dir.mkdir(parents=True, exist_ok=True)
        local_archive = transfer_dir / "wrf4palm_input.tar.gz"
        with tarfile.open(local_archive, "w:gz") as archive:
            for path in local_files:
                archive.add(path, arcname=path.name)
        if not exe.upload_file(local_archive, remote_archive):
            return json.dumps({
                "status": "failed",
                "error": "从本地 wrf_output Artifact 上传 WRF4PALM 输入失败",
            }, ensure_ascii=False)
        ec, extract_out, extract_err = exe.execute(
            f"tar xzf '{remote_archive}' -C '{wrf_output_dir}' 2>&1"
        )
        exe.execute(f"rm -f '{remote_archive}' 2>/dev/null")
        local_archive.unlink(missing_ok=True)
        if ec != 0:
            return json.dumps({
                "status": "failed",
                "error": f"解压 WRF4PALM 输入失败: {extract_err or extract_out}",
            }, ensure_ascii=False)
        source_location = str(local_files[0].parent)
        transfer_mode = "local_upload"

    _, verify_out, _ = exe.execute(
        f"find {shlex.quote(wrf_output_dir)} -maxdepth 1 -type f "
        f"-name {shlex.quote(f'wrfout_{selected_domain}_*')} "
        "2>/dev/null | wc -l"
    )
    copied = int(verify_out.strip()) if verify_out.strip().isdigit() else 0
    if copied == 0:
        return json.dumps({
            "status": "failed",
            "error": "WRF4PALM 输入目录中没有成功准备任何 wrfout 文件",
        }, ensure_ascii=False)

    _, prepared_files_out, _ = exe.execute(
        f"find {shlex.quote(wrf_output_dir)} -maxdepth 1 -type f "
        f"-name {shlex.quote(f'wrfout_{selected_domain}_*')} "
        "2>/dev/null | sort"
    )
    prepared_files = [
        line.strip()
        for line in (prepared_files_out or "").splitlines()
        if line.strip()
    ]
    recommended_z_origin = _estimate_remote_wrf4palm_z_origin(
        exe,
        wrf_output_dir,
    )
    artifact_id = _register_palm_data_artifact(
        project_id,
        conversation_id,
        simulation_case_id,
        workflow_step_id,
        name="WRF4PALM WRF input data",
        artifact_type="wrf4palm_input",
        locations=[
            {"kind": "remote_directory", "path": wrf_output_dir},
            *[
                {"kind": "remote_file", "path": path}
                for path in prepared_files
            ],
        ],
        source_tool="prepare_wrf4palm_data",
        source={
            "project_id": wrf_project_id,
            "conversation_id": wrf_conversation_id,
            "simulation_case_id": wrf_simulation_case_id,
            "software_run_id": wrf_software_run_id,
            "artifact_id": wrf_artifact_id,
        },
        metadata={
            "source_project_id": wrf_project_id,
            "source_conversation_id": wrf_conversation_id,
            "source_software_run_id": wrf_software_run_id,
            "source_simulation_case_id": wrf_simulation_case_id,
            "source_artifact_ids": [wrf_artifact_id],
            "source_location": source_location,
            "transfer_mode": transfer_mode,
            "wrf_domain": selected_domain,
            "files_copied": copied,
            "remote_directory": wrf_output_dir,
            "remote_files": prepared_files,
            "recommended_palm_z_origin": recommended_z_origin,
            "recommended_palm_z_origin_source": (
                "mean HGT from prepared WRF input"
                if recommended_z_origin is not None
                else ""
            ),
        },
    )

    return json.dumps({
        "status": "succeeded",
        "artifact_id": artifact_id,
        "source_software_run_id": wrf_software_run_id,
        "source_project_id": wrf_project_id,
        "source_conversation_id": wrf_conversation_id,
        "source_simulation_case_id": wrf_simulation_case_id,
        "source_artifact_id": wrf_artifact_id,
        "source": source_location,
        "target": wrf_output_dir,
        "wrf_domain": selected_domain,
        "files_copied": copied,
        "remote_files": prepared_files,
        "recommended_palm_z_origin": recommended_z_origin,
        "hint": (
            "WRF 数据已就绪。generate_wrf4palm_config 中 wrf_output_path 应设为 "
            "./wrf_output/；如果没有来自 static driver 的 origin_z，可使用 "
            "recommended_palm_z_origin 作为 palm_z_origin。"
        ),
    }, ensure_ascii=False)


_handle_prepare_wrf4palm_data.parameters = PREPARE_WRF4PALM_DATA_SCHEMA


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
    _handle_validate_palm_config,
    _handle_check_palm_env,
    _handle_run_palmpy,
    _handle_run_wrf4palm,
    _handle_run_palm,
    _handle_check_palm_job,
    _handle_collect_palm_outputs,
    _handle_inspect_palm_output,
    _handle_validate_palm_output,
    _handle_validate_palm_era5,
    _handle_download_dem_srtm,
    _handle_download_landuse_esri,
    _handle_download_building_osm,
    _handle_clip_raster,
    _handle_reproject_vector,
    _handle_upload_palm_data,
    _handle_list_wrf_outputs_for_wrf4palm,
    _handle_prepare_wrf4palm_data,
    # Q-Loop 诊断
    _handle_diagnose_palm_log,
]
