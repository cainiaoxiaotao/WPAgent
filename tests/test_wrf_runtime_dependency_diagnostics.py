from pathlib import Path

from agent.tools.wrf.tools import (
    _extract_missing_runtime_files,
    _rsl_log_candidates,
)
from app.functions.namelist_pair_validation import validate_namelist_pair
from app.functions.provider_wrf import _read_namelist_int


_WPS = """&share
 max_dom = 1,
 start_date = '2026-05-22_12:00:00',
 end_date = '2026-05-22_15:00:00',
 interval_seconds = 3600,
/
&geogrid
 parent_id = 1,
 parent_grid_ratio = 1,
 i_parent_start = 1,
 j_parent_start = 1,
 e_we = 100,
 e_sn = 100,
 dx = 9000,
 dy = 9000,
 map_proj = 'lambert',
 ref_lat = 30.54,
 ref_lon = 104.31,
 truelat1 = 30.54,
 truelat2 = 30.54,
 stand_lon = 104.31,
 geog_data_res = 'default',
 geog_data_path = '/geog',
/
&ungrib
 out_format = 'WPS',
 prefix = 'FILE',
/
&metgrid
 fg_name = 'FILE',
/
"""


_WRF = """&time_control
 run_days = 0,
 run_hours = 3,
 interval_seconds = 3600,
 start_year = 2026,
 start_month = 5,
 start_day = 22,
 start_hour = 12,
 end_year = 2026,
 end_month = 5,
 end_day = 22,
 end_hour = 15,
/
&domains
 max_dom = 1,
 time_step = 45,
 e_we = 100,
 e_sn = 100,
 dx = 9000,
 dy = 9000,
 parent_id = 1,
 parent_grid_ratio = 1,
 i_parent_start = 1,
 j_parent_start = 1,
/
&physics
 mp_physics = 8,
 cu_physics = 1,
 ra_lw_physics = 4,
 ra_sw_physics = 4,
 bl_pbl_physics = 1,
 sf_sfclay_physics = 1,
 sf_surface_physics = 2,
 ghg_input = 0,
/
&dynamics
 hybrid_opt = 1,
/
&bdy_control
 specified = .true.,
 nested = .false.,
/
&namelist_quilt
 nio_tasks_per_group = 0,
 nio_groups = 1,
/
"""


def test_diagnose_rsl_extracts_explicit_missing_runtime_file():
    """rsl 中的缺文件错误必须作为运行目录依赖问题优先暴露。"""
    rsl = """taskid: 0 hostname: node
-------------- FATAL CALLED ---------------
CLWRF: 'CAMtr_volume_mixing_ratio' does not exist
-------------------------------------------
Fortran runtime error: Cannot open file 'namelist.input': No such file or directory
"""

    evidence = _extract_missing_runtime_files(rsl)

    assert any("CAMtr_volume_mixing_ratio" in item for item in evidence)
    assert any("namelist.input" in item for item in evidence)


def test_rsl_candidates_resolve_software_run_id():
    """SoftwareRun ID 必须指向本次隔离运行目录。"""
    candidates = _rsl_log_candidates(
        "swrun_20260729_140417_24ea8e",
        "/remote/WRF/test/em_real",
    )

    assert candidates[0] == (
        "/remote/WRF/test/em_real/runs/"
        "swrun_20260729_140417_24ea8e/wrf/rsl.error.0000"
    )


def test_rsl_candidates_preserve_direct_log_path():
    """调用方提供具体日志文件时不能再次追加文件名。"""
    path = "/remote/run/rsl.error.0000"

    candidates = _rsl_log_candidates(path, "/remote/WRF/test/em_real")

    assert candidates[0] == path


def test_namelist_validation_rejects_unverified_cam_workaround(tmp_path: Path):
    """无依据 CAM 参数不能作为 CAMtr 缺文件的修复方式进入执行阶段。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _WRF.replace(" ghg_input = 0,\n", " ghg_input = 0,\n cam_abs_dim1 = 0,\n"),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(item["category"] == "unsupported_parameter" for item in result["errors"])


def test_read_namelist_int_reads_scalar_ghg_input(tmp_path: Path):
    """provider 的轻量解析用于判断运行目录条件依赖。"""
    path = tmp_path / "namelist.input"
    path.write_text("&physics\n ghg_input = 0,\n/\n", encoding="utf-8")

    assert _read_namelist_int(path, "ghg_input") == 0
