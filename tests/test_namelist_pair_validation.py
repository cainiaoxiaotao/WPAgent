"""真实 WPS／WRF namelist 文件校验测试。"""

from __future__ import annotations

import pytest

pytest.importorskip("f90nml")

from app.functions.namelist_pair_validation import (
    _check_fdda,
    validate_namelist_pair,
    validate_wps_namelist,
)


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
 start_minute = 0,
 start_second = 0,
 end_year = 2026,
 end_month = 5,
 end_day = 22,
 end_hour = 15,
 end_minute = 0,
 end_second = 0,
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


_NESTED_WPS = """&share
 max_dom = 4,
 start_date = '2026-05-22_06:00:00','2026-05-22_06:00:00','2026-05-22_06:00:00','2026-05-22_06:00:00',
 end_date = '2026-05-22_15:00:00','2026-05-22_15:00:00','2026-05-22_15:00:00','2026-05-22_15:00:00',
 interval_seconds = 3600,
/
&geogrid
 parent_id = 1, 1, 2, 3,
 parent_grid_ratio = 1, 3, 3, 3,
 i_parent_start = 1, 41, 31, 27,
 j_parent_start = 1, 41, 31, 27,
 e_we = 109, 85, 73, 61,
 e_sn = 109, 85, 73, 61,
 dx = 27000,
 dy = 27000,
 map_proj = 'lambert',
 ref_lat = 30.54,
 ref_lon = 104.31,
 truelat1 = 30.0,
 truelat2 = 60.0,
 stand_lon = 104.31,
/
&ungrib
 out_format = 'WPS',
 prefix = 'FILE',
/
&metgrid
 fg_name = 'FILE',
/
"""


def test_validate_namelist_pair_reads_saved_files(tmp_path):
    """校验器必须从真实文件读取 WPS／WRF 参数。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(_WRF, encoding="utf-8")

    result = validate_namelist_pair(
        wps_path,
        wrf_path,
        environment_snapshot={
            "era5_data": {"detected_interval_seconds": 3600},
            "software": {"wrf_version": "v4.7.1"},
        },
    )

    assert result["valid"] is True
    assert result["error_count"] == 0


def test_validate_namelist_pair_accepts_wrf_root_parent_zero(tmp_path):
    """WRF d01 的 parent_id=0 是合法约定，不能与 WPS d01=1 误判冲突。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _WRF.replace("parent_id = 1,", "parent_id = 0,"),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is True


def test_validate_namelist_pair_rejects_soil_lsm_without_soil_levels(tmp_path):
    """需要土壤输入的陆面方案不能与零土壤层组合。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _WRF.replace(
            " max_dom = 1,\n",
            " max_dom = 1,\n num_metgrid_soil_levels = 0,\n",
            1,
        ),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        "num_metgrid_soil_levels=0" in item["message"]
        for item in result["errors"]
    )


def test_validate_namelist_pair_rejects_fractional_seaice_without_noah(tmp_path):
    """fractional sea ice 不能与非 Noah 的陆面方案组合。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _WRF.replace(
            " sf_surface_physics = 2,\n",
            " sf_surface_physics = 1,\n fractional_seaice = 1,\n",
        ),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        "fractional_seaice=1" in item["message"]
        for item in result["errors"]
    )


def _wrf_with_fdda(
    obs_twindo: float,
    *,
    fdda_end: float = 180.0,
) -> str:
    """为单层公开校验用例添加完整的观测 nudging 配置。"""
    wrf = _WRF.replace(
        " end_second = 0,\n/",
        """ end_second = 0,
 auxinput11_interval_s = 180,
 auxinput11_end_h = 3,
/""",
    )
    return wrf + f"""
&fdda
 obs_nudge_opt = 1,
 fdda_start = 0.0,
 fdda_end = {fdda_end},
 obs_nudge_wind = 1,
 obs_coef_wind = 0.0006,
 obs_nudge_temp = 0,
 obs_nudge_mois = 0,
 obs_rinxy = 300.0,
 obs_rinsig = 0.005,
 obs_twindo = {obs_twindo},
 obs_ionf = 2,
 obs_idynin = 0,
 obs_dtramp = 0.0,
 max_obs = 150000,
/
"""


def test_validate_namelist_pair_accepts_half_hour_fdda_window(tmp_path):
    """obs_twindo 使用小时，30 分钟必须写为 0.5。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(_wrf_with_fdda(0.5), encoding="utf-8")

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is True
    assert not any(item["category"] == "fdda" for item in result["errors"])


def test_validate_namelist_pair_rejects_minutes_written_as_fdda_hours(tmp_path):
    """obs_twindo=30 代表 30 小时，必须拦截常见的分钟／小时混淆。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(_wrf_with_fdda(30.0), encoding="utf-8")

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        item["category"] == "fdda" and "30 分钟必须写为 0.5" in item["message"]
        for item in result["errors"]
    )


def test_validate_namelist_pair_rejects_hours_written_as_fdda_minutes(tmp_path):
    """3 小时模拟的 fdda_end 应为 180 分钟，不能照抄 run_hours=3。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(_wrf_with_fdda(0.5, fdda_end=3.0), encoding="utf-8")

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        item["category"] == "fdda" and "疑似误用了小时" in item["message"]
        for item in result["errors"]
    )


def test_validate_namelist_pair_rejects_seconds_in_auxinput11_interval(tmp_path):
    """秒数必须写入带 _s 后缀的 time_control 参数。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _wrf_with_fdda(0.5).replace(
            "auxinput11_interval_s = 180,",
            "auxinput11_interval = 1800,",
        ),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        item["category"] == "fdda" and "若值表示秒" in item["message"]
        for item in result["errors"]
    )


def test_validate_namelist_pair_rejects_copied_fdda_end_as_auxinput_hours(tmp_path):
    """fdda_end 是分钟，auxinput11_end_h 是小时，不能复制同一个数值。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _wrf_with_fdda(0.5).replace(
            "auxinput11_end_h = 3,",
            "auxinput11_end_h = 180,",
        ),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        item["category"] == "fdda" and "前者单位是小时、后者单位是分钟" in item["message"]
        for item in result["errors"]
    )


def test_validate_namelist_pair_rejects_float_auxinput_end_hours(tmp_path):
    """WRF Registry 的整数参数不能写成浮点字面量。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _wrf_with_fdda(0.5).replace(
            "auxinput11_end_h = 3,",
            "auxinput11_end_h = 3.0,",
        ),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        item["category"] == "fdda" and "不能写成 3.0" in item["message"]
        for item in result["errors"]
    )


def test_validate_namelist_pair_rejects_float_auxinput_interval(tmp_path):
    """带秒后缀的输入间隔仍然是整数参数。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _wrf_with_fdda(0.5).replace(
            "auxinput11_interval_s = 180,",
            "auxinput11_interval_s = 180.0,",
        ),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        item["category"] == "fdda" and "不能写成 240.0" in item["message"]
        for item in result["errors"]
    )


def test_validate_namelist_pair_rejects_array_for_single_fdda_parameter(tmp_path):
    """obs_idynin 等全局控制参数不能按 domain 展开。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _wrf_with_fdda(0.5).replace(
            "obs_idynin = 0,",
            "obs_idynin = 0, 0,",
        ),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        item["category"] == "fdda" and "obs_idynin 是单值参数" in item["message"]
        for item in result["errors"]
    )


def test_validate_namelist_pair_requires_coefficient_for_enabled_variable(tmp_path):
    """启用温度 nudging 时必须提供逐域 obs_coef_temp。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _wrf_with_fdda(0.5).replace(
            "obs_nudge_temp = 0,",
            "obs_nudge_temp = 1,",
        ),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(
        item["category"] == "fdda" and "obs_coef_temp" in item["message"]
        for item in result["errors"]
    )


def test_fdda_validation_rejects_scalar_values_for_nested_domains():
    """四层配置不得依赖 WRF 为缺失的逐 domain 参数补默认值。"""
    errors: list[dict[str, str]] = []
    warnings: list[dict[str, str]] = []

    _check_fdda(
        {
            "obs_nudge_opt": [0, 0, 0, 1],
            "fdda_start": 0.0,
            "fdda_end": 9.0,
            "obs_nudge_wind": [0, 0, 0, 1],
            "obs_coef_wind": 0.0006,
            "obs_rinxy": 300.0,
            "obs_twindo": 0.5,
            "obs_ionf": 2,
            "max_obs": 150000,
        },
        {
            "run_hours": 9,
            "auxinput11_interval_s": [180, 180, 180, 180],
            "auxinput11_end_h": [9, 9, 9, 9],
        },
        4,
        lambda category, message: errors.append(
            {"category": category, "message": message}
        ),
        lambda category, message: warnings.append(
            {"category": category, "message": message}
        ),
    )

    assert errors
    assert any("必须显式提供 4 个逐 domain 值" in item["message"] for item in errors)


def test_validate_namelist_pair_defaults_missing_minutes_and_seconds(tmp_path):
    """WRF 只写到 hour 时，minute/second 应按 0 处理。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(
        _WRF
        .replace(" start_minute = 0,\n", "")
        .replace(" start_second = 0,\n", "")
        .replace(" end_minute = 0,\n", "")
        .replace(" end_second = 0,\n", ""),
        encoding="utf-8",
    )

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is True


def test_validate_wps_namelist_rejects_root_parent_zero(tmp_path):
    """WPS d01 的 parent_id 必须保持为 1。"""
    wps_path = tmp_path / "namelist.wps"
    wps_path.write_text(
        _WPS.replace("parent_id = 1,", "parent_id = 0,"),
        encoding="utf-8",
    )

    result = validate_wps_namelist(wps_path)

    assert result["valid"] is False
    assert any("WPS d01" in item["message"] for item in result["errors"])


def test_validate_wps_namelist_rejects_child_domain_on_parent_edge(tmp_path):
    """子域贴着父域边界会导致边界污染，WPS 阶段必须直接拒绝。"""
    wps_path = tmp_path / "namelist.wps"
    wps_path.write_text(
        """&share
 max_dom = 2,
 start_date = '2026-05-22_12:00:00','2026-05-22_12:00:00',
 end_date = '2026-05-22_15:00:00','2026-05-22_15:00:00',
 interval_seconds = 3600,
/
&geogrid
 parent_id = 1, 1,
 parent_grid_ratio = 1, 3,
 i_parent_start = 1, 1,
 j_parent_start = 1, 1,
 e_we = 121, 61,
 e_sn = 121, 61,
 dx = 9000,
 dy = 9000,
/
&ungrib
 out_format = 'WPS',
 prefix = 'FILE',
/
&metgrid
 fg_name = 'FILE',
/
""",
        encoding="utf-8",
    )

    result = validate_wps_namelist(wps_path)

    assert result["valid"] is False
    assert any("距父域边界不足" in item["message"] for item in result["errors"])


def test_validate_wps_namelist_rejects_unrealistic_outer_domain(tmp_path):
    """防止把最内层网格数按嵌套比逐层乘回 d01，生成荒唐大区域。"""
    wps_path = tmp_path / "namelist.wps"
    wps_path.write_text(
        """&share
 max_dom = 4,
 start_date = '2026-05-22_11:00:00','2026-05-22_11:00:00','2026-05-22_11:00:00','2026-05-22_11:00:00',
 end_date = '2026-05-22_15:00:00','2026-05-22_15:00:00','2026-05-22_15:00:00','2026-05-22_15:00:00',
 interval_seconds = 3600,
/
&geogrid
 parent_id = 1, 1, 2, 3,
 parent_grid_ratio = 1, 3, 3, 3,
 i_parent_start = 1, 271, 91, 31,
 j_parent_start = 1, 271, 91, 31,
 e_we = 811, 271, 91, 31,
 e_sn = 811, 271, 91, 31,
 dx = 27000,
 dy = 27000,
/
&ungrib
 out_format = 'WPS',
 prefix = 'FILE',
/
&metgrid
 fg_name = 'FILE',
/
""",
        encoding="utf-8",
    )

    result = validate_wps_namelist(wps_path)

    assert result["valid"] is False
    assert any("d01 水平跨度过大" in item["message"] for item in result["errors"])


def test_validate_wps_namelist_accepts_centered_nested_domain(tmp_path):
    """结构化中心要求与正确嵌套位置一致时应通过空间门禁。"""
    wps_path = tmp_path / "namelist.wps"
    wps_path.write_text(_NESTED_WPS, encoding="utf-8")

    result = validate_wps_namelist(
        wps_path,
        domain_requirement={
            "target_domain": "d04",
            "mode": "center",
            "latitude": 30.54,
            "longitude": 104.31,
            "tolerance_km": 2,
        },
    )

    assert result["valid"] is True
    assert result["domain_geometry"]["passed"] is True
    assert result["domain_geometry"]["offset_km"] < 1


def test_validate_wps_namelist_normalizes_legacy_center_requirement(tmp_path):
    """旧的 center.lat/lon 写法也应被归一化为顶层经纬度后校验。"""
    wps_path = tmp_path / "namelist.wps"
    wps_path.write_text(_NESTED_WPS, encoding="utf-8")

    result = validate_wps_namelist(
        wps_path,
        domain_requirement={
            "target_domain": "d04",
            "mode": "center",
            "center": {"lat": 30.54, "lon": 104.31},
            "tolerance_km": 2,
        },
    )

    assert result["valid"] is True
    assert result["domain_geometry"]["passed"] is True
    assert result["domain_geometry"]["target"]["latitude"] == pytest.approx(30.54)
    assert result["domain_geometry"]["target"]["longitude"] == pytest.approx(104.31)


def test_validate_wps_namelist_requires_nested_domain_target(tmp_path):
    """多重嵌套不能因案例未记录结构化目标而跳过空间校验。"""
    wps_path = tmp_path / "namelist.wps"
    wps_path.write_text(_NESTED_WPS, encoding="utf-8")

    result = validate_wps_namelist(wps_path)

    assert result["valid"] is False
    assert any(
        "缺少 SimulationCase.metadata.domain_requirement" in item["message"]
        for item in result["errors"]
    )


def test_validate_wps_namelist_rejects_displaced_nested_domain(tmp_path):
    """子域虽未越界，但实际中心偏离用户目标时必须拒绝。"""
    wps_path = tmp_path / "namelist.wps"
    wps_path.write_text(
        _NESTED_WPS
        .replace("i_parent_start = 1, 41, 31, 27", "i_parent_start = 1, 13, 7, 7")
        .replace("j_parent_start = 1, 41, 31, 27", "j_parent_start = 1, 13, 7, 7"),
        encoding="utf-8",
    )

    result = validate_wps_namelist(
        wps_path,
        domain_requirement={
            "target_domain": "d04",
            "mode": "center",
            "latitude": 30.54,
            "longitude": 104.31,
            "tolerance_km": 2,
        },
    )

    assert result["valid"] is False
    report = result["domain_geometry"]
    assert report["passed"] is False
    assert report["offset_km"] > 1000
    assert report["suggested_i_parent_start"] == [1, 41, 31, 27]
    assert any(item["category"] == "domain_geometry" for item in result["errors"])


def test_validate_wps_namelist_accepts_optimal_integer_center_with_default_tolerance(
    tmp_path,
):
    """默认中心容差应接纳整数父网格上无法继续消除的最优离散残差。"""
    wps_path = tmp_path / "namelist.wps"
    wps_path.write_text(
        _NESTED_WPS
        .replace(
            "i_parent_start = 1, 41, 31, 27",
            "i_parent_start = 1, 37, 27, 31",
        )
        .replace(
            "j_parent_start = 1, 41, 31, 27",
            "j_parent_start = 1, 37, 27, 31",
        )
        .replace("e_we = 109, 85, 73, 61", "e_we = 100, 85, 85, 85")
        .replace("e_sn = 109, 85, 73, 61", "e_sn = 100, 85, 85, 85"),
        encoding="utf-8",
    )

    result = validate_wps_namelist(
        wps_path,
        domain_requirement={
            "target_domain": "d04",
            "mode": "center",
            "latitude": 30.54,
            "longitude": 104.31,
        },
    )

    report = result["domain_geometry"]
    assert result["valid"] is True
    assert report["passed"] is True
    assert report["optimal_integer_position"] is True
    assert report["tolerance_adjusted"] is True
    assert report["default_tolerance_km"] == 2.0
    assert report["tolerance_km"] == pytest.approx(3 * 2**0.5 / 2)
    assert any(
        item["category"] == "domain_geometry" for item in result["warnings"]
    )


def test_validate_wps_namelist_keeps_explicit_center_tolerance_strict(tmp_path):
    """用户显式给出的中心容差不能被自动离散容差放宽。"""
    wps_path = tmp_path / "namelist.wps"
    wps_path.write_text(
        _NESTED_WPS
        .replace(
            "i_parent_start = 1, 41, 31, 27",
            "i_parent_start = 1, 37, 27, 31",
        )
        .replace(
            "j_parent_start = 1, 41, 31, 27",
            "j_parent_start = 1, 37, 27, 31",
        )
        .replace("e_we = 109, 85, 73, 61", "e_we = 100, 85, 85, 85")
        .replace("e_sn = 109, 85, 73, 61", "e_sn = 100, 85, 85, 85"),
        encoding="utf-8",
    )

    result = validate_wps_namelist(
        wps_path,
        domain_requirement={
            "target_domain": "d04",
            "mode": "center",
            "latitude": 30.54,
            "longitude": 104.31,
            "tolerance_km": 2.0,
        },
    )

    report = result["domain_geometry"]
    assert result["valid"] is False
    assert report["passed"] is False
    assert report["optimal_integer_position"] is True
    assert report["tolerance_adjusted"] is False
    assert report["tolerance_km"] == 2.0


def test_validate_namelist_pair_rejects_cross_file_time_mismatch(tmp_path):
    """WPS 与 WRF 的时间间隔不一致必须拒绝。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(_WRF.replace("interval_seconds = 3600", "interval_seconds = 10800"), encoding="utf-8")

    result = validate_namelist_pair(wps_path, wrf_path)

    assert result["valid"] is False
    assert any(item["category"] == "cross_file" for item in result["errors"])


def test_validate_namelist_pair_accepts_list_lifecycle_constraints(tmp_path):
    """自然语言列表型生命周期约束不能导致校验器内部崩溃。"""
    wps_path = tmp_path / "namelist.wps"
    wrf_path = tmp_path / "namelist.input"
    wps_path.write_text(_WPS, encoding="utf-8")
    wrf_path.write_text(_WRF, encoding="utf-8")

    result = validate_namelist_pair(
        wps_path,
        wrf_path,
        hard_constraints=["最内层分辨率 1km", "必须使用 FDDA"],
        success_criteria=["WRF 输出覆盖目标时段"],
        environment_snapshot={
            "era5_data": {"detected_interval_seconds": 3600},
            "software": {"wrf_version": "v4.7.1"},
        },
    )

    assert result["valid"] is True
