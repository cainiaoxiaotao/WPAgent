"""Level 3 交叉验证 — 模拟输出与参考数据对比。

对比模式 (check_type):
  - era5: WRF vs ERA5 (默认, stage="wrf")
  - palm_vs_wrf: PALM vs WRF (默认, stage="palm")
  - custom: 用户自定义 (execute_python → results_file)

ERA5 检查:
  - surface_temperature: T2 vs t2m → MAE/RMSE/bias/correlation
  - surface_wind: WSPD10 + WD10 vs u10/v10 → MAE/RMSE/bias
  - wind_profiles: U/V vs u/v (opt-in, 需垂直坐标变量)

PALM vs WRF 检查:
  - mean_wind_profile: PALM u_mean,v_mean vs WRF u,v 剖面
  - mean_theta_profile: PALM theta vs WRF theta 剖面

Custom:
  - 读取 execute_python 产出的 results_file JSON
  - 校验结构, 包装为标准 L3 报告格式
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import xarray as xr

# ── 阈值常量 (用户可通过 params_json.thresholds 覆盖) ─────────────────────

L3_DEFAULT_THRESHOLDS: dict[str, tuple[float, float]] = {
    "t2_mae":         (3.0, 5.0),    # K:  plausible ≤ 3.0, questionable ≤ 5.0
    "wspd10_mae":     (2.0, 3.5),    # m/s
    "wd10_mae":       (30.0, 60.0),  # degrees
    "wind_profile":   (3.0, 5.0),    # m/s per level
    "palm_wind":      (2.0, 3.5),    # m/s
    "palm_theta":     (3.0, 5.0),    # K
    # Radar obs wind verification
    "radar_wspd_mae": (2.0, 4.0),    # m/s: WRF vs radar wind speed
    "radar_wd_mae":   (30.0, 60.0),  # degrees
    "radar_u_mae":    (2.0, 4.0),    # m/s: u component
    "radar_v_mae":    (2.0, 4.0),    # m/s: v component
}


# ── 小工具 ──────────────────────────────────────────────────────────────────


def _find_var(ds: xr.Dataset, candidates: list[str]) -> str | None:
    for name in candidates:
        if name in ds.variables:
            return name
    return None


def _safe_float(value) -> float | None:
    """把 NetCDF 属性或坐标值安全转换为 float。"""
    try:
        arr = np.asarray(value)
        if arr.size == 0:
            return None
        result = float(arr.ravel()[0])
        if np.isfinite(result):
            return result
    except Exception:
        return None
    return None


def _wrf_horizontal_resolution_km(ds_wrf: xr.Dataset) -> float | None:
    """读取 WRF 水平网格分辨率，优先使用全局属性 DX/DY。"""
    dx = _safe_float(ds_wrf.attrs.get("DX"))
    dy = _safe_float(ds_wrf.attrs.get("DY"))
    values = [v / 1000.0 for v in (dx, dy) if v and v > 0]
    if values:
        return float(np.nanmean(values))

    lat_name = _find_var(ds_wrf, ["XLAT", "lat", "latitude"])
    lon_name = _find_var(ds_wrf, ["XLONG", "lon", "longitude"])
    if not lat_name or not lon_name:
        return None

    try:
        lat = ds_wrf[lat_name]
        lon = ds_wrf[lon_name]
        if "Time" in lat.dims:
            lat = lat.isel(Time=0)
        if "Time" in lon.dims:
            lon = lon.isel(Time=0)
        lat_vals = np.asarray(lat.values, dtype=float)
        lon_vals = np.asarray(lon.values, dtype=float)
        lat_step = np.nanmedian(np.abs(np.diff(lat_vals, axis=0))) * 111.32
        mid_lat = float(np.nanmedian(lat_vals))
        lon_step = (
            np.nanmedian(np.abs(np.diff(lon_vals, axis=-1)))
            * 111.32
            * max(np.cos(np.deg2rad(mid_lat)), 0.01)
        )
        values = [v for v in (lat_step, lon_step) if np.isfinite(v) and v > 0]
        return float(np.nanmean(values)) if values else None
    except Exception:
        return None


def _find_coord(ds: xr.Dataset, candidates: list[str]) -> str | None:
    """查找 Dataset 的坐标或变量名。"""
    for name in candidates:
        if name in ds.coords or name in ds.variables:
            return name
    return None


def _reference_horizontal_resolution_km(ds_ref: xr.Dataset) -> float | None:
    """估算参考数据水平分辨率，支持 ERA5 常见 lat/lon 命名。"""
    lat_name = _find_coord(ds_ref, ["latitude", "lat", "XLAT"])
    lon_name = _find_coord(ds_ref, ["longitude", "lon", "XLONG"])
    if not lat_name or not lon_name:
        return None

    try:
        lat = np.asarray(ds_ref[lat_name].values, dtype=float)
        lon = np.asarray(ds_ref[lon_name].values, dtype=float)
        lat_flat = lat.ravel()
        lon_flat = lon.ravel()
        lat_step_deg = np.nanmedian(np.abs(np.diff(np.unique(lat_flat))))
        lon_step_deg = np.nanmedian(np.abs(np.diff(np.unique(lon_flat))))
        mid_lat = float(np.nanmedian(lat_flat))
        values = []
        if np.isfinite(lat_step_deg) and lat_step_deg > 0:
            values.append(lat_step_deg * 111.32)
        if np.isfinite(lon_step_deg) and lon_step_deg > 0:
            values.append(lon_step_deg * 111.32 * max(np.cos(np.deg2rad(mid_lat)), 0.01))
        return float(np.nanmean(values)) if values else None
    except Exception:
        return None


def _era5_scale_context(ds_wrf: xr.Dataset, ds_era5: xr.Dataset) -> dict:
    """判断 WRF 与 ERA5 是否存在显著水平尺度不匹配。"""
    wrf_km = _wrf_horizontal_resolution_km(ds_wrf)
    ref_km = _reference_horizontal_resolution_km(ds_era5)
    if not wrf_km or not ref_km:
        return {
            "scale_mismatch": False,
            "reason": "无法可靠估算 WRF 或参考数据分辨率。",
        }

    ratio = max(wrf_km, ref_km) / max(min(wrf_km, ref_km), 1e-6)
    mismatch = ratio >= 3.0
    return {
        "scale_mismatch": mismatch,
        "wrf_resolution_km": round(wrf_km, 3),
        "reference_resolution_km": round(ref_km, 3),
        "resolution_ratio": round(ratio, 2),
        "reason": (
            "WRF 与参考数据水平分辨率差异较大，直接逐点或小区域平均误差不能单独判定模拟失败。"
            if mismatch else
            "WRF 与参考数据水平分辨率差异在可直接比较范围内。"
        ),
        "recommended_actions": [
            "优先选择与 ERA5 分辨率更接近的 WRF 外层 domain 进行 L3 对比。",
            "若必须验证高分辨率 domain，先将 WRF 输出聚合到参考数据网格或参考数据代表尺度后再比较。",
            "1 km 细网格更适合使用雷达、站点观测或用户定义 L4 专项验证作为主要证据。",
        ],
    }


def _apply_scale_context(
    check_name: str,
    plausibility: str,
    message: str,
    metrics: dict,
    scale_context: dict | None,
) -> tuple[str, str, dict]:
    """在尺度不匹配时把普通阈值失败转为需要尺度处理。"""
    details: dict = {}
    if scale_context:
        details["scale_context"] = scale_context
    if not scale_context or not scale_context.get("scale_mismatch"):
        return plausibility, message, details

    metrics["scale_mismatch"] = True
    metrics["resolution_ratio"] = scale_context.get("resolution_ratio")
    if plausibility == "implausible":
        return (
            "scale_mismatch",
            (
                f"{message}；但 {check_name} 存在显著尺度不匹配，"
                "该误差不能直接作为 WRF 失败结论，需改用外层 domain、聚合后对比或 L4 专项验证。"
            ),
            details,
        )
    return plausibility, f"{message}；已记录尺度差异，解释结论时需说明代表性差异。", details


# ── L3 调度器 ────────────────────────────────────────────────────────────────


def run_l3_checks(
    sim_path: str | list[str],
    obs_path: str,
    stage: str,
    stage_config: dict,
    check_type: str = "era5",
    checks: list[str] | None = None,
    domain: int = 1,
    thresholds: dict | None = None,
    results_file: str = "",
) -> list[dict]:
    """L3 调度器 — 根据 check_type 路由到对应检查逻辑。

    Args:
        sim_path: 模拟输出文件路径 (wrfout / PALM .nc)
        obs_path: 参考数据文件路径 (ERA5 .nc / WRF wrfout / 自定义)
        stage: "wrf" | "palm"
        check_type: "era5" | "palm_vs_wrf" | "radar" | "custom"
        checks: 要执行的检查列表 (默认全部)
        domain: WRF 域编号 (ERA5 模式)
        thresholds: 覆盖默认阈值
        results_file: custom 模式时, execute_python 产出的结果文件

    Returns:
        [{check_name, passed, plausibility, message, details}, ...]
    """
    from app.common.artifact import _filesystem_path

    if isinstance(sim_path, list):
        sim_path = [str(_filesystem_path(item)) for item in sim_path]
    else:
        sim_path = str(_filesystem_path(sim_path))
    obs_path = str(_filesystem_path(obs_path))

    merged_thresholds = dict(L3_DEFAULT_THRESHOLDS)
    if thresholds:
        merged_thresholds.update(thresholds)

    if check_type == "era5":
        return _run_era5_checks(sim_path, obs_path, checks, domain, merged_thresholds)
    elif check_type == "palm_vs_wrf":
        return _run_palm_wrf_checks(sim_path, obs_path, checks, merged_thresholds)
    elif check_type == "radar":
        return _run_radar_checks(sim_path, obs_path, checks, domain, merged_thresholds)
    elif check_type == "custom":
        return _load_custom_results(results_file)
    else:
        return [_l3_result("check_type", "implausible", f"未知 check_type: {check_type}",
                           metrics={})]


# ── ERA5 检查 ──────────────────────────────────────────────────────────────


def _run_era5_checks(
    sim_path: str | list[str], obs_path: str,
    checks: list[str] | None,
    domain: int,
    thresholds: dict,
) -> list[dict]:
    """WRF vs ERA5: surface_temperature, surface_wind, wind_profiles."""
    try:
        ds_wrf = _open_wrf_outputs(sim_path, domain, checks)
    except Exception as e:
        return [_l3_result("era5", "implausible", f"无法打开 WRF 文件: {e}", metrics={})]
    try:
        ds_era5 = xr.open_dataset(obs_path)
    except Exception as e:
        ds_wrf.close()
        return [_l3_result("era5", "implausible", f"无法打开 ERA5 文件: {e}", metrics={})]

    scale_context = _era5_scale_context(ds_wrf, ds_era5)

    # 时间对齐
    time_pairs = _align_times(ds_wrf, ds_era5)
    if not time_pairs:
        ds_wrf.close()
        ds_era5.close()
        return [_l3_result("era5", "implausible", "无法对齐 WRF 与 ERA5 时间轴", metrics={})]

    results: list[dict] = []
    try:
        if not checks or "surface_temperature" in checks:
            results.append(_check_surface_temperature(ds_wrf, ds_era5, time_pairs, thresholds, scale_context))
        if not checks or "surface_wind" in checks:
            results.append(_check_surface_wind(ds_wrf, ds_era5, time_pairs, thresholds, scale_context))
        if checks and "wind_profiles" in checks:
            results.append(_check_wind_profiles(ds_wrf, ds_era5, time_pairs, domain, thresholds, scale_context))
    finally:
        ds_wrf.close()
        ds_era5.close()

    return results


def _check_surface_temperature(
    ds_wrf: xr.Dataset, ds_era5: xr.Dataset,
    time_pairs: list[tuple[int, int]], thresholds: dict,
    scale_context: dict | None = None,
) -> dict:
    """T2 vs t2m: MAE / RMSE / bias / Pearson r."""
    metrics = {}
    issues = []

    t2_var = _find_var(ds_wrf, ["T2", "t2", "T_2M"])
    t2m_var = _find_var(ds_era5, ["t2m", "T2M", "2t", "2m_temperature"])

    if not t2_var or not t2m_var:
        missing = []
        if not t2_var: missing.append(f"WRF.T2")
        if not t2m_var: missing.append(f"ERA5.t2m")
        return _l3_result("surface_temperature", "implausible",
                          f"缺少温度变量: {missing}", metrics={})

    try:
        t2_vals, t2m_vals, alignment = _aligned_surface_series(
            ds_wrf[t2_var],
            ds_era5[t2m_var],
            ds_wrf,
            time_pairs,
        )

        metrics["mae_K"] = round(_mae(t2_vals, t2m_vals), 3)
        metrics["rmse_K"] = round(_rmse(t2_vals, t2m_vals), 3)
        metrics["bias_K"] = round(_bias(t2_vals, t2m_vals), 3)
        metrics.update(alignment)
        if len(t2_vals) >= 3:
            metrics["correlation"] = round(_correlation(t2_vals, t2m_vals), 3)
    except Exception as e:
        return _l3_result("surface_temperature", "implausible",
                          f"温度对比执行异常: {e}", metrics=metrics)

    plausibility, msg = _apply_thresholds(metrics.get("mae_K", 999), thresholds["t2_mae"])
    plausibility, message, details = _apply_scale_context(
        "surface_temperature",
        plausibility,
        f"T2 vs t2m: MAE={metrics.get('mae_K','?')}K, "
        f"RMSE={metrics.get('rmse_K','?')}K, "
        f"bias={metrics.get('bias_K','?')}K" +
        (f", r={metrics['correlation']}" if "correlation" in metrics else ""),
        metrics,
        scale_context,
    )
    return _l3_result("surface_temperature", plausibility,
                      message,
                      metrics=metrics,
                      details=details)


def _check_surface_wind(
    ds_wrf: xr.Dataset, ds_era5: xr.Dataset,
    time_pairs: list[tuple[int, int]], thresholds: dict,
    scale_context: dict | None = None,
) -> dict:
    """风速 + 风向对比: WSPD10 vs wspd, WD10 vs wdir."""
    metrics = {}

    u10_var = _find_var(ds_wrf, ["U10", "u10"])
    v10_var = _find_var(ds_wrf, ["V10", "v10"])

    if not (u10_var and v10_var):
        return _l3_result("surface_wind", "implausible",
                          "WRF 缺少 U10/V10", metrics={})

    try:
        wrf_indices = [pair[0] for pair in time_pairs]
        era5_indices = [pair[1] for pair in time_pairs]
        u10_grid = _select_time_indices(ds_wrf[u10_var], wrf_indices)
        v10_grid = _select_time_indices(ds_wrf[v10_var], wrf_indices)
        u10_field, v10_field, rotation_applied = _rotate_wrf_wind_to_earth(
            ds_wrf,
            u10_grid,
            v10_grid,
            wrf_indices,
        )

        if u10_era5 := _find_var(ds_era5, ["u10", "U10", "10u"]):
            v10_e_var = _find_var(ds_era5, ["v10", "V10", "10v"])
            if v10_e_var:
                u10_e_field = _interpolate_reference_to_wrf_grid(
                    _select_time_indices(ds_era5[u10_era5], era5_indices),
                    ds_wrf,
                )
                v10_e_field = _interpolate_reference_to_wrf_grid(
                    _select_time_indices(ds_era5[v10_e_var], era5_indices),
                    ds_wrf,
                )
                u10 = _spatial_mean_timeseries(u10_field)
                v10 = _spatial_mean_timeseries(v10_field)
                u10_e = _spatial_mean_timeseries(u10_e_field)
                v10_e = _spatial_mean_timeseries(v10_e_field)
                wspd_sim = np.sqrt(u10**2 + v10**2)
                wspd_obs = np.sqrt(u10_e**2 + v10_e**2)

                metrics["wspd_mae_ms"] = round(_mae(wspd_sim, wspd_obs), 3)
                metrics["wspd_rmse_ms"] = round(_rmse(wspd_sim, wspd_obs), 3)
                metrics["wspd_bias_ms"] = round(_bias(wspd_sim, wspd_obs), 3)
                metrics["matched_time_steps"] = len(time_pairs)
                metrics["spatial_alignment"] = "era5_interpolated_to_wrf_grid"
                metrics["wrf_wind_rotation_applied"] = rotation_applied
                metrics["wind_direction_method"] = "domain_mean_earth_relative_vector"

                # 风向对比 (圆形差)
                try:
                    wd_mae = _wd_mae(u10, v10, u10_e, v10_e)
                    metrics["wd_mae_deg"] = round(wd_mae, 1)
                except Exception:
                    metrics["wd_mae_deg"] = None
            else:
                return _l3_result("surface_wind", "implausible",
                                  "ERA5 缺少 v10", metrics=metrics)
        else:
            return _l3_result("surface_wind", "implausible",
                              "ERA5 缺少 u10", metrics=metrics)
    except Exception as e:
        return _l3_result("surface_wind", "implausible",
                          f"风速对比异常: {e}", metrics=metrics)

    wspd_mae = metrics.get("wspd_mae_ms", 999)
    plaus, msg = _apply_thresholds(wspd_mae, thresholds["wspd10_mae"])

    detail = f"WSPD MAE={wspd_mae}m/s, RMSE={metrics.get('wspd_rmse_ms','?')}m/s"
    if metrics.get("wd_mae_deg") is not None:
        wd_plaus, _ = _apply_thresholds(metrics["wd_mae_deg"], thresholds["wd10_mae"])
        detail += f", WD MAE={metrics['wd_mae_deg']}°"
        # 取风速和风向中更严格的判定
        if wd_plaus == "implausible":
            plaus = "implausible"
            msg += "; 风向偏差过大"

    plaus, detail, details = _apply_scale_context(
        "surface_wind",
        plaus,
        detail,
        metrics,
        scale_context,
    )
    return _l3_result("surface_wind", plaus, detail, metrics=metrics, details=details)


def _check_wind_profiles(
    ds_wrf: xr.Dataset, ds_era5: xr.Dataset,
    time_pairs: list[tuple[int, int]], domain: int, thresholds: dict,
    scale_context: dict | None = None,
) -> dict:
    """垂直风廓线对比 (domain center)."""
    u_var = _find_var(ds_wrf, ["U", "u"])
    v_var = _find_var(ds_wrf, ["V", "v"])
    ph_var = _find_var(ds_wrf, ["PH", "ph"])
    phb_var = _find_var(ds_wrf, ["PHB", "phb"])
    u_e_var = _find_var(ds_era5, ["u", "U"])
    v_e_var = _find_var(ds_era5, ["v", "V"])

    if not (u_var and v_var and ph_var and phb_var and u_e_var and v_e_var):
        missing = [n for n, v in [("WRF.U", u_var), ("WRF.V", v_var),
                                   ("WRF.PH", ph_var), ("WRF.PHB", phb_var),
                                   ("ERA5.u", u_e_var), ("ERA5.v", v_e_var)] if not v]
        return _l3_result("wind_profiles", "questionable",
                          f"缺少变量, 跳过廓线对比: {missing}", metrics={})

    try:
        wrf_time_idx, era5_time_idx = time_pairs[len(time_pairs) // 2]

        # WRF 中心点剖面
        sn, we = ds_wrf.dims.get("south_north", 0), ds_wrf.dims.get("west_east", 0)
        if sn and we:
            cx, cy = we // 2, sn // 2
        else:
            cx, cy = 0, 0

        u_wrf = ds_wrf[u_var].isel(Time=wrf_time_idx, south_north=cy, west_east=cx).values
        v_wrf = ds_wrf[v_var].isel(Time=wrf_time_idx, south_north=cy, west_east=cx).values

        # WRF 高度: (PH+PHB)/g (destagger)
        ph = ds_wrf[ph_var].isel(Time=wrf_time_idx, south_north=cy, west_east=cx).values
        phb = ds_wrf[phb_var].isel(Time=wrf_time_idx, south_north=cy, west_east=cx).values
        z_stag = (ph + phb) / 9.81
        z_wrf = 0.5 * (z_stag[:-1] + z_stag[1:])  # destagger

        # ERA5 中心点剖面 (按距离最近格点)
        lat_center = float(ds_wrf.XLAT.isel(Time=0, south_north=cy, west_east=cx))
        lon_center = float(ds_wrf.XLONG.isel(Time=0, south_north=cy, west_east=cx))
        era5_lat = float(ds_era5.lat.sel(lat=lat_center, method="nearest"))
        era5_lon = float(ds_era5.lon.sel(lon=lon_center, method="nearest"))

        u_e = ds_era5[u_e_var].isel(time=era5_time_idx).sel(lat=era5_lat, lon=era5_lon).values
        v_e = ds_era5[v_e_var].isel(time=era5_time_idx).sel(lat=era5_lat, lon=era5_lon).values
        # ERA5 近似高度 (从气压层估算)
        levels = ds_era5.level.values if "level" in ds_era5.dims else []
        z_era5 = _pressure_to_height(levels) if len(levels) > 0 else np.array([])

        # 插值到公共高度
        ws_wrf = np.sqrt(u_wrf**2 + v_wrf**2)
        ws_era5 = np.sqrt(u_e**2 + v_e**2)

        if len(z_wrf) > 0 and len(z_era5) > 0:
            z_min = max(z_wrf.min(), z_era5.min())
            z_max = min(z_wrf.max(), z_era5.max())
            if z_max > z_min:
                z_common = np.linspace(z_min, z_max, 50)
                ws_wrf_interp = np.interp(z_common, z_wrf, ws_wrf)
                ws_era5_interp = np.interp(z_common, z_era5, ws_era5)
                mae_profile = _mae(ws_wrf_interp, ws_era5_interp)
            else:
                mae_profile = float(np.nanmean(np.abs(ws_wrf - ws_era5[:len(ws_wrf)])))
        else:
            mae_profile = float(np.nanmean(np.abs(ws_wrf - ws_era5[:len(ws_wrf)])))

        metrics = {"wind_profile_mae_ms": round(mae_profile, 3)}

    except Exception as e:
        return _l3_result("wind_profiles", "questionable",
                          f"风廓线对比异常: {e}", metrics={})

    plaus, _ = _apply_thresholds(mae_profile, thresholds["wind_profile"])
    plaus, message, details = _apply_scale_context(
        "wind_profiles",
        plaus,
        f"风廓线 MAE={metrics['wind_profile_mae_ms']} m/s",
        metrics,
        scale_context,
    )
    return _l3_result("wind_profiles", plaus,
                      message,
                      metrics=metrics,
                      details=details)


# ── PALM vs WRF 检查 ─────────────────────────────────────────────────────


def _run_palm_wrf_checks(
    sim_path: str, obs_path: str,
    checks: list[str] | None,
    thresholds: dict,
) -> list[dict]:
    """PALM vs WRF: 对比平均剖面."""
    try:
        ds_palm = xr.open_dataset(sim_path)
    except Exception as e:
        return [_l3_result("palm_vs_wrf", "implausible", f"无法打开 PALM 文件: {e}", metrics={})]
    try:
        ds_wrf = xr.open_dataset(obs_path)
    except Exception as e:
        ds_palm.close()
        return [_l3_result("palm_vs_wrf", "implausible", f"无法打开 WRF 文件: {e}", metrics={})]

    results: list[dict] = []
    try:
        if not checks or "mean_wind_profile" in checks:
            results.append(_check_palm_wind(ds_palm, ds_wrf, thresholds))
        if not checks or "mean_theta_profile" in checks:
            results.append(_check_palm_theta(ds_palm, ds_wrf, thresholds))
    finally:
        ds_palm.close()
        ds_wrf.close()

    return results


def _check_palm_wind(
    ds_palm: xr.Dataset, ds_wrf: xr.Dataset, thresholds: dict,
) -> dict:
    """PALM 平均风廓线 vs WRF."""
    metrics = {}
    u_p = _find_var(ds_palm, ["u", "U", "u_av", "U_AV"])
    v_p = _find_var(ds_palm, ["v", "V", "v_av", "V_AV"])
    u_w = _find_var(ds_wrf, ["U", "u"])
    v_w = _find_var(ds_wrf, ["V", "v"])

    if not (u_p and v_p and u_w and v_w):
        return _l3_result("mean_wind_profile", "implausible",
                          "缺少风场变量", metrics={})

    try:
        # PALM 水平 + 时间平均
        avg_dims = [d for d in ds_palm[u_p].dims if d not in ("z", "zu", "zw", "nz")]
        u_mean = ds_palm[u_p].mean(dim=avg_dims).values
        v_mean = ds_palm[v_p].mean(dim=avg_dims).values
        ws_palm = np.sqrt(u_mean**2 + v_mean**2)

        # WRF 水平平均 (取中间时间步)
        time_dim_w = _find_dim_name(ds_wrf[u_w], ["Time", "time"])
        if time_dim_w:
            mid_t = ds_wrf[u_w].sizes[time_dim_w] // 2
            u_wrf = ds_wrf[u_w].isel({time_dim_w: mid_t}).mean(dim=["south_north", "west_east"]).values
            v_wrf = ds_wrf[v_w].isel({time_dim_w: mid_t}).mean(dim=["south_north", "west_east"]).values
        else:
            u_wrf = ds_wrf[u_w].mean(dim=["south_north", "west_east"]).values
            v_wrf = ds_wrf[v_w].mean(dim=["south_north", "west_east"]).values
        ws_wrf = np.sqrt(u_wrf**2 + v_wrf**2)

        # 对齐到相同长度
        n = min(len(ws_palm), len(ws_wrf))
        mae = _mae(ws_palm[:n], ws_wrf[:n])
        metrics["wind_profile_mae_ms"] = round(mae, 3)
    except Exception as e:
        return _l3_result("mean_wind_profile", "questionable",
                          f"风廓线对比异常: {e}", metrics=metrics)

    plaus, _ = _apply_thresholds(metrics.get("wind_profile_mae_ms", 999), thresholds["palm_wind"])
    return _l3_result("mean_wind_profile", plaus,
                      f"PALM vs WRF 风廓线 MAE={metrics['wind_profile_mae_ms']} m/s",
                      metrics=metrics)


def _check_palm_theta(
    ds_palm: xr.Dataset, ds_wrf: xr.Dataset, thresholds: dict,
) -> dict:
    """PALM 平均位温廓线 vs WRF."""
    metrics = {}
    theta_p = _find_var(ds_palm, ["theta", "pt", "THETA", "PT"])
    t_w = _find_var(ds_wrf, ["T", "t"])

    if not theta_p:
        return _l3_result("mean_theta_profile", "questionable",
                          "PALM 缺少位温变量 theta/pt", metrics={})

    try:
        avg_dims = [d for d in ds_palm[theta_p].dims if d not in ("z", "zu", "zw", "nz")]
        theta_mean = ds_palm[theta_p].mean(dim=avg_dims).values

        if t_w:
            time_dim_w = _find_dim_name(ds_wrf[t_w], ["Time", "time"])
            if time_dim_w:
                mid_t = ds_wrf[t_w].sizes[time_dim_w] // 2
                t_wrf = ds_wrf[t_w].isel({time_dim_w: mid_t}).mean(
                    dim=["south_north", "west_east"]).values
            else:
                t_wrf = ds_wrf[t_w].mean(dim=["south_north", "west_east"]).values
            theta_wrf = t_wrf + 300  # WRF T = theta - 300
        else:
            return _l3_result("mean_theta_profile", "questionable",
                              "WRF 缺少 T 变量", metrics={})

        n = min(len(theta_mean), len(theta_wrf))
        rmse = _rmse(theta_mean[:n], theta_wrf[:n])
        metrics["theta_rmse_K"] = round(rmse, 3)
    except Exception as e:
        return _l3_result("mean_theta_profile", "questionable",
                          f"位温对比异常: {e}", metrics=metrics)

    plaus, _ = _apply_thresholds(metrics.get("theta_rmse_K", 999), thresholds["palm_theta"])
    return _l3_result("mean_theta_profile", plaus,
                      f"PALM vs WRF 位温 RMSE={metrics['theta_rmse_K']} K",
                      metrics=metrics)


# ── Radar OBS_DOMAIN 交叉验证 ─────────────────────────────────────────


def _run_radar_checks(
    sim_path: str, obs_path: str,
    checks: list[str] | None,
    domain: int,
    thresholds: dict,
) -> list[dict]:
    """WRF vs 雷达观测: 解析 OBS_DOMAIN 文件并逐时次对比风场。"""
    # 1. 解析 OBS_DOMAIN
    radar_data = _parse_obs_domain(obs_path)
    if radar_data["status"] == "failed":
        return [_l3_result("radar", "implausible", radar_data["error"], metrics={})]

    station_lat = radar_data["lat"]
    station_lon = radar_data["lon"]
    reports = radar_data["reports"]
    if not reports:
        return [_l3_result("radar", "implausible", "OBS_DOMAIN 无有效观测报告",
                           metrics={})]

    # 2. 打开 wrfout
    try:
        ds_wrf = xr.open_dataset(sim_path)
    except Exception as e:
        return [_l3_result("radar", "implausible", f"无法打开 WRF 文件: {e}", metrics={})]

    try:
        results = _check_radar_wind(ds_wrf, reports, station_lat, station_lon,
                                     thresholds, checks)
    finally:
        ds_wrf.close()

    if not results:
        return [_l3_result("radar", "questionable", "无有效对比结果", metrics={})]
    return results


def _parse_obs_domain(path: str) -> dict:
    """解析 WRF OBS_DOMAIN{domain}01 文件。

    OBS_DOMAIN 格式 (FORMAT 104):
      line 0:  ' YYYYMMDDHHMMSS'          (14 字符时间戳)
      line 1:  '   lat      lon'           (站点的纬度和经度)
      line 2:  '  station_id            PROFILER'
      line 3:  '  FM-35 PROFILER  CDWL  elev  T  F  n_levels'
      line 4+:  FORMAT 104 数据行 (每层一行, 12 个浮点数):
                pressure(Pa) qc height(m) qc temp qc u qc v qc missing qc
    """
    try:
        lines = Path(path).read_text(encoding="ascii").splitlines()
    except Exception as e:
        return {"status": "failed", "error": f"无法读取 OBS_DOMAIN: {e}"}

    reports = []
    station_lat = station_lon = None
    index = 0

    while index + 3 < len(lines):
        line0 = lines[index]
        # 时间戳: 列 1-15 (14 字符)
        ts_str = line0[1:15].strip() if len(line0) > 14 else ""
        if len(ts_str) != 14 or not ts_str.isdigit():
            index += 1
            continue

        # 解析 lat/lon
        try:
            fields = lines[index + 1].split()
            lat, lon = float(fields[0]), float(fields[1])
            if station_lat is None:
                station_lat, station_lon = lat, lon
        except (ValueError, IndexError):
            index += 1
            continue

        # 解析 level count (第 4 行最后一个字段)
        header_fields = lines[index + 3].split()
        try:
            n_levels = int(header_fields[-1])
        except (ValueError, IndexError):
            index += 1
            continue

        if n_levels <= 0 or index + 4 + n_levels > len(lines):
            index += 1
            continue

        # 解析各层数据
        levels = []
        for offset in range(n_levels):
            raw = lines[index + 4 + offset].split()
            if len(raw) != 12:
                continue
            try:
                vals = [float(v) for v in raw]
            except ValueError:
                continue

            pressure_pa = vals[0]
            height_m = vals[2]
            u_ms = vals[6]
            v_ms = vals[8]

            # 基本校验
            if pressure_pa <= 8000 or height_m < -1000:
                continue
            if abs(u_ms) > 200 or abs(v_ms) > 200:
                continue

            levels.append({
                "height_msl": height_m,
                "u": u_ms,
                "v": v_ms,
                "wspd": float(np.sqrt(u_ms**2 + v_ms**2)),
            })

        if levels:
            reports.append({
                "timestamp": ts_str,
                "levels": levels,
            })

        index += 4 + n_levels

    if not reports:
        return {"status": "failed", "error": "OBS_DOMAIN 文件为空或格式错误"}

    return {
        "status": "succeeded",
        "lat": station_lat,
        "lon": station_lon,
        "reports": reports,
    }


def _check_radar_wind(
    ds_wrf: xr.Dataset,
    reports: list[dict],
    station_lat: float,
    station_lon: float,
    thresholds: dict,
    checks: list[str] | None,
) -> list[dict]:
    """WRF vs 雷达观测: 风场对比。

    对每个观测时次:
      1. 在 wrfout 中寻找最近时间步
      2. 找到雷达站最近的 WRF 网格点
      3. 提取 U/V 剖面并插值到观测高度
      4. 计算风速、风向
      5. 计算误差指标
    """
    # ── 1. 准备 WRF 时间轴 ─────────────────────────────────────────
    wrf_times, sim_start = _get_wrf_times(ds_wrf)
    if not wrf_times:
        return [_l3_result("radar_wind", "implausible", "无法解析 wrfout 时间轴",
                           metrics={})]

    # ── 2. 定位雷达站的最近网格点 ──────────────────────────────────
    try:
        xlat = ds_wrf.XLAT if "XLAT" in ds_wrf else ds_wrf.XLAT_M
        xlon = ds_wrf.XLONG if "XLONG" in ds_wrf else ds_wrf.XLONG_M
        lat2d = xlat.isel(Time=0).values if "Time" in xlat.dims else xlat.values
        lon2d = xlon.isel(Time=0).values if "Time" in xlon.dims else xlon.values
    except Exception as e:
        return [_l3_result("radar_wind", "implausible",
                           f"无法读取网格坐标: {e}", metrics={})]

    dist = (lat2d - station_lat)**2 + (lon2d - station_lon)**2
    j_idx, i_idx = np.unravel_index(np.argmin(dist), dist.shape)
    actual_dist = np.sqrt((lat2d[j_idx, i_idx] - station_lat)**2 +
                          (lon2d[j_idx, i_idx] - station_lon)**2)

    # ── 3. 预提取 WRF U/V 和高度 ────────────────────────────────────
    u_var = _find_var(ds_wrf, ["U", "u"])
    v_var = _find_var(ds_wrf, ["V", "v"])
    ph_var = _find_var(ds_wrf, ["PH", "ph"])
    phb_var = _find_var(ds_wrf, ["PHB", "phb"])
    missing_vars = [n for n, v in [("U", u_var), ("V", v_var)] if not v]
    if missing_vars:
        return [_l3_result("radar_wind", "implausible",
                           f"WRF 缺少风场变量: {missing_vars}", metrics={})]

    # ── 4. 逐时次对比 ──────────────────────────────────────────────
    all_wspd_errors: list[float] = []
    all_wspd_bias: list[float] = []
    all_wd_errors: list[float] = []
    all_u_errors: list[float] = []
    all_v_errors: list[float] = []
    matched_count = 0
    total_levels = 0

    for report in reports:
        ts_str = report["timestamp"]
        obs_dt = _parse_obs_timestamp(ts_str)
        if obs_dt is None:
            continue

        # 找最近 WRF 时间步
        time_diffs = [abs((wt - obs_dt).total_seconds()) for wt in wrf_times]
        nearest_idx = int(np.argmin(time_diffs))
        min_diff_seconds = time_diffs[nearest_idx]
        # 超过 3 小时就跳过
        if min_diff_seconds > 10800:
            continue

        matched_count += 1

        # WRF 高度剖面
        heights = _get_wrf_heights(ds_wrf, ph_var, phb_var,
                                   nearest_idx, j_idx, i_idx)

        # WRF U/V 剖面 (destagger)
        u_profile = _get_wrf_wind(ds_wrf, u_var, nearest_idx, j_idx, i_idx)
        v_profile = _get_wrf_wind(ds_wrf, v_var, nearest_idx, j_idx, i_idx)

        n_levels = min(len(u_profile), len(v_profile), len(heights))
        if n_levels < 2:
            continue

        heights = heights[:n_levels]
        u_profile = u_profile[:n_levels]
        v_profile = v_profile[:n_levels]

        # 对每个观测高度插值并计算误差
        for obs_lev in report["levels"]:
            h_obs = obs_lev["height_msl"]
            u_obs = obs_lev["u"]
            v_obs = obs_lev["v"]
            wspd_obs = obs_lev["wspd"]

            # WRF 最低/最高高度范围检查
            if h_obs < heights[0] or h_obs > heights[-1]:
                continue

            # 线性插值
            u_sim = float(np.interp(h_obs, heights, u_profile))
            v_sim = float(np.interp(h_obs, heights, v_profile))
            wspd_sim = float(np.sqrt(u_sim**2 + v_sim**2))

            all_wspd_errors.append(abs(wspd_sim - wspd_obs))
            all_wspd_bias.append(wspd_sim - wspd_obs)
            all_u_errors.append(abs(u_sim - u_obs))
            all_v_errors.append(abs(v_sim - v_obs))

            # 风向误差 (圆形差)
            wd_sim = np.degrees(np.arctan2(u_sim, v_sim)) % 360
            wd_obs_val = np.degrees(np.arctan2(u_obs, v_obs)) % 360
            diff = abs(wd_sim - wd_obs_val)
            all_wd_errors.append(float(np.minimum(diff, 360 - diff)))

            total_levels += 1

    if total_levels < 1:
        return [_l3_result("radar_wind", "questionable",
                           "无有效对比: 检查时间/高度范围是否匹配", metrics={})]

    # ── 5. 聚合指标 ────────────────────────────────────────────────
    metrics = {
        "wspd_mae_ms": round(float(np.mean(all_wspd_errors)), 3),
        "wspd_rmse_ms": round(float(np.sqrt(np.mean(np.array(all_wspd_errors)**2))), 3),
        "wspd_bias_ms": round(float(np.mean(all_wspd_bias)), 3),
        "wd_mae_deg": round(float(np.mean(all_wd_errors)), 1),
        "u_mae_ms": round(float(np.mean(all_u_errors)), 3),
        "v_mae_ms": round(float(np.mean(all_v_errors)), 3),
        "n_observations": total_levels,
        "n_time_matches": matched_count,
        "station_dist_deg": round(float(actual_dist), 5),
    }

    wspd_plaus, _ = _apply_thresholds(metrics["wspd_mae_ms"],
                                       thresholds["radar_wspd_mae"])
    wd_plaus, _ = _apply_thresholds(metrics["wd_mae_deg"],
                                      thresholds["radar_wd_mae"])
    # 取更严格的判定
    plaus = "implausible" if (wspd_plaus == "implausible" or wd_plaus == "implausible") else \
            "questionable" if (wspd_plaus == "questionable" or wd_plaus == "questionable") else \
            "plausible"

    msg = (f"WRF vs 雷达: WSPD MAE={metrics['wspd_mae_ms']} m/s, "
           f"WD MAE={metrics['wd_mae_deg']}° ({total_levels} 观测, "
           f"{matched_count} 时次, 距离={actual_dist:.4f}°)")

    return [_l3_result("radar_wind", plaus, msg, metrics=metrics)]


def _get_wrf_times(ds_wrf: xr.Dataset) -> tuple[list, object]:
    """从 wrfout 中提取 datetime 时间轴。"""
    import pandas as pd

    start_str = ds_wrf.attrs.get("START_DATE", "") or ds_wrf.attrs.get("SIMULATION_START_DATE", "")
    if not start_str:
        return [], None

    try:
        start = pd.Timestamp(start_str.replace("_", " "))
    except Exception:
        return [], None

    if "XTIME" in ds_wrf.variables:
        xt = ds_wrf.XTIME.values
        if hasattr(xt, "dtype") and "datetime" in str(xt.dtype):
            wrf_times = list(pd.DatetimeIndex(xt))
        else:
            wrf_times = [start + pd.Timedelta(minutes=float(m)) for m in xt]
    elif "Times" in ds_wrf.variables:
        wrf_times = []
        for t_str in ds_wrf.Times.values:
            t_decoded = t_str.decode("utf-8") if isinstance(t_str, bytes) else t_str
            wrf_times.append(pd.Timestamp(t_decoded.replace("_", " ")))
    else:
        n = ds_wrf.sizes.get("Time", 1)
        wrf_times = [start + pd.Timedelta(hours=i) for i in range(n)]

    return wrf_times, start


def _parse_obs_timestamp(ts_str: str):
    """解析 OBS_DOMAIN 时间戳 YYYYMMDDHHMMSS → datetime。"""
    import pandas as pd
    try:
        return pd.Timestamp(ts_str)
    except Exception:
        return None


def _get_wrf_heights(
    ds_wrf: xr.Dataset,
    ph_var: str | None,
    phb_var: str | None,
    time_idx: int,
    j_idx: int,
    i_idx: int,
) -> np.ndarray:
    """计算 WRF 模型层 MSL 高度 (destagger 到质量点)。"""
    if ph_var and phb_var:
        try:
            ph = ds_wrf[ph_var].isel(Time=time_idx,
                                     south_north=j_idx, west_east=i_idx).values
            phb = ds_wrf[phb_var].isel(Time=time_idx,
                                       south_north=j_idx, west_east=i_idx).values
            z_stag = (ph + phb) / 9.80665
            z = 0.5 * (z_stag[:-1] + z_stag[1:])
            return z
        except Exception:
            pass
    # 回退: 等间距假设
    nz = ds_wrf.sizes.get("bottom_top", ds_wrf.sizes.get("num_metgrid_levels", 40))
    return np.arange(nz, dtype=float) * 200.0


def _get_wrf_wind(
    ds_wrf: xr.Dataset,
    var_name: str,
    time_idx: int,
    j_idx: int,
    i_idx: int,
) -> np.ndarray:
    """提取 WRF 风场剖面 (destagger 到质量点)。"""
    try:
        da = ds_wrf[var_name]
    except KeyError:
        return np.array([])

    # 判断维度和 destagger
    dims = da.dims
    sel = {"Time": time_idx}

    # 根据变量找空间维
    has_sn = any("south_north" in d for d in dims)
    has_we = any("west_east" in d for d in dims)

    if var_name.upper() == "U":
        # U 在 west_east_stag 上，需要平均到质量点
        we_stag = [d for d in dims if "west_east" in d]
        if we_stag:
            sel[we_stag[0]] = slice(i_idx, i_idx + 2)
            profile = da.isel(**sel).mean(dim=we_stag[0]).values
        else:
            profile = da.isel(**sel).values
    elif var_name.upper() == "V":
        # V 在 south_north_stag 上
        sn_stag = [d for d in dims if "south_north" in d]
        if sn_stag:
            sel[sn_stag[0]] = slice(j_idx, j_idx + 2)
            profile = da.isel(**sel).mean(dim=sn_stag[0]).values
        else:
            profile = da.isel(**sel).values
    else:
        profile = da.isel(**sel).values

    # Flatten to 1D
    return np.asarray(profile).ravel()


# ── Custom 模式 ──────────────────────────────────────────────────────────


def _load_custom_results(results_file: str) -> list[dict]:
    """读取 execute_python 产出的结果文件, 校验并包装."""
    path = Path(results_file)
    if not path.exists():
        return [_l3_result("custom", "implausible",
                           f"结果文件不存在: {results_file}", metrics={})]

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception as e:
        return [_l3_result("custom", "implausible",
                           f"结果文件解析失败: {e}", metrics={})]

    # 校验: data 应为列表, 每项含 check_name, plausibility, message
    if isinstance(data, dict):
        data = [data]

    results = []
    for item in data:
        cn = item.get("check_name", "unknown")
        pl = item.get("plausibility", "questionable")
        msg = item.get("message", "")
        metrics = item.get("details", item.get("metrics", {}))
        if isinstance(metrics, dict) and "metrics" not in item:
            pass
        results.append(_l3_result(cn, pl, msg, metrics=metrics,
                                   details=item.get("details", {})))
    return results


# ── 时间/空间对齐辅助 ─────────────────────────────────────────────────────


def _open_wrf_outputs(
    sim_path: str | list[str],
    domain: int,
    checks: list[str] | None,
) -> xr.Dataset:
    """打开一个 WRF 文件，或按 domain 合并目录/文件列表中的多个输出。"""
    raw_paths = [sim_path] if isinstance(sim_path, str) else sim_path
    paths: list[Path] = []
    for raw_path in raw_paths:
        path = Path(raw_path)
        if path.is_dir():
            paths.extend(sorted(path.glob(f"wrfout_d{domain:02d}_*")))
        elif path.is_file():
            paths.append(path)

    paths = list(dict.fromkeys(paths))
    if not paths:
        raise FileNotFoundError(f"未找到 d{domain:02d} 的 WRF 输出: {sim_path}")
    if len(paths) == 1:
        return xr.open_dataset(paths[0])

    surface_vars = {
        "T2", "U10", "V10", "COSALPHA", "SINALPHA",
        "XLAT", "XLONG", "XTIME", "Times",
    }
    if checks and "wind_profiles" in checks:
        surface_vars.update({"U", "V", "PH", "PHB"})

    datasets: list[xr.Dataset] = []
    first_attrs: dict = {}
    for index, path in enumerate(paths):
        with xr.open_dataset(path) as source:
            if index == 0:
                first_attrs = dict(source.attrs)
            keep = [name for name in surface_vars if name in source.variables]
            datasets.append(source[keep].load())

    combined = xr.concat(
        datasets,
        dim="Time",
        data_vars="all",
        coords="minimal",
        compat="override",
        combine_attrs="override",
    )
    combined.attrs.update(first_attrs)
    combined.attrs["L3_SOURCE_FILE_COUNT"] = len(paths)
    return combined


def _align_times(
    ds_wrf: xr.Dataset,
    ds_era5: xr.Dataset,
) -> list[tuple[int, int]]:
    """返回相互独立的 ``(WRF 索引, ERA5 索引)`` 时间配对。"""
    import pandas as pd

    era5_time_name = _find_coord(ds_era5, ["time", "valid_time", "Time"])
    n_wrf = ds_wrf.sizes.get("Time", 0)
    n_era5 = ds_era5.sizes.get(era5_time_name, 0) if era5_time_name else 0
    if not n_wrf or not n_era5:
        return []

    # 从 WRF 全局属性读取起始时间
    start_str = ds_wrf.attrs.get("START_DATE", "") or ds_wrf.attrs.get("SIMULATION_START_DATE", "")
    if start_str:
        try:
            start = pd.Timestamp(start_str.replace('_', ' '))
            # XTIME: minutes from simulation start
            if "XTIME" in ds_wrf.variables:
                xtime_values = np.asarray(ds_wrf.XTIME.values).ravel()
                if np.issubdtype(xtime_values.dtype, np.datetime64):
                    wrf_times = list(pd.DatetimeIndex(xtime_values))
                else:
                    wrf_times = [
                        start + pd.Timedelta(minutes=float(value))
                        for value in xtime_values
                    ]
            elif "Time" in ds_wrf.dims:
                # 假设每步等间隔, 从 seconds since start 推断
                wrf_times = [start + pd.Timedelta(seconds=float(i * 3600))
                             for i in range(n_wrf)]
            else:
                return [(i, i) for i in range(min(n_wrf, n_era5))]
        except Exception:
            return [(i, i) for i in range(min(n_wrf, n_era5))]
    else:
        # 无起始时间, 按步数对齐
        return [(i, i) for i in range(min(n_wrf, n_era5))]

    # 匹配 ERA5 最近时间
    era5_times = pd.DatetimeIndex(ds_era5[era5_time_name].values)
    pairs: list[tuple[int, int]] = []
    for wrf_index, wrf_time in enumerate(wrf_times):
        diffs = np.abs(era5_times - wrf_time)
        era5_index = int(np.argmin(diffs))
        pairs.append((wrf_index, era5_index))
    return pairs


def _select_time_indices(da: xr.DataArray, indices: list[int]) -> xr.DataArray:
    """使用属于当前数据集的索引选择时间，避免混用 WRF/ERA5 索引。"""
    time_dim = _find_dim_name(da, ["Time", "time", "t"])
    if time_dim is None:
        return da
    return da.isel({time_dim: indices})


def _wrf_target_grid(ds_wrf: xr.Dataset) -> tuple[xr.DataArray, xr.DataArray]:
    """提取 WRF 经纬度网格，供参考数据插值到相同空间范围。"""
    lat_name = _find_var(ds_wrf, ["XLAT", "XLAT_M", "lat", "latitude"])
    lon_name = _find_var(ds_wrf, ["XLONG", "XLONG_M", "lon", "longitude"])
    if not lat_name or not lon_name:
        raise ValueError("WRF 输出缺少 XLAT/XLONG，无法执行空间对齐")

    lat = ds_wrf[lat_name]
    lon = ds_wrf[lon_name]
    if "Time" in lat.dims:
        lat = lat.isel(Time=0)
    if "Time" in lon.dims:
        lon = lon.isel(Time=0)
    return lat, lon


def _interpolate_reference_to_wrf_grid(
    da: xr.DataArray,
    ds_wrf: xr.Dataset,
) -> xr.DataArray:
    """把规则经纬度参考场插值到 WRF 网格，禁止对整个参考区域直接求平均。"""
    lat_name = _find_coord(da.to_dataset(name="_value"), ["latitude", "lat", "XLAT"])
    lon_name = _find_coord(da.to_dataset(name="_value"), ["longitude", "lon", "XLONG"])
    if not lat_name or not lon_name:
        raise ValueError("参考数据缺少 latitude/longitude 坐标，无法与 WRF 空间对齐")
    if da[lat_name].ndim != 1 or da[lon_name].ndim != 1:
        raise ValueError("参考数据不是规则经纬度网格，当前 ERA5 对齐方法不适用")

    target_lat, target_lon = _wrf_target_grid(ds_wrf)
    ref_lon = np.asarray(da[lon_name].values, dtype=float)
    target_lon_values = np.asarray(target_lon.values, dtype=float)
    if np.nanmin(ref_lon) >= 0 and np.nanmin(target_lon_values) < 0:
        target_lon = xr.DataArray(
            target_lon_values % 360,
            dims=target_lon.dims,
            coords=target_lon.coords,
        )
    elif np.nanmax(ref_lon) <= 180 and np.nanmax(target_lon_values) > 180:
        target_lon = xr.DataArray(
            (target_lon_values + 180) % 360 - 180,
            dims=target_lon.dims,
            coords=target_lon.coords,
        )

    aligned = da.interp({lat_name: target_lat, lon_name: target_lon})
    finite_fraction = float(np.isfinite(aligned.values).mean())
    if finite_fraction < 0.9:
        raise ValueError(
            f"ERA5 对 WRF 网格的有效覆盖率仅为 {finite_fraction:.1%}，"
            "参考数据未完整覆盖模拟区域"
        )
    return aligned


def _spatial_mean_timeseries(da: xr.DataArray) -> np.ndarray:
    """保留时间维，对其余空间或单层维度求平均。"""
    time_dim = _find_dim_name(da, ["Time", "time", "t"])
    if time_dim is None:
        return np.array([float(np.nanmean(da.values))])
    avg_dims = [dim for dim in da.dims if dim != time_dim]
    if avg_dims:
        da = da.mean(dim=avg_dims)
    return np.asarray(da.values, dtype=float).ravel()


def _aligned_surface_series(
    wrf_da: xr.DataArray,
    era5_da: xr.DataArray,
    ds_wrf: xr.Dataset,
    time_pairs: list[tuple[int, int]],
) -> tuple[np.ndarray, np.ndarray, dict]:
    """提取已完成时间配对和空间对齐的 WRF/ERA5 区域平均序列。"""
    wrf_indices = [pair[0] for pair in time_pairs]
    era5_indices = [pair[1] for pair in time_pairs]
    wrf_selected = _select_time_indices(wrf_da, wrf_indices)
    era5_selected = _select_time_indices(era5_da, era5_indices)
    era5_aligned = _interpolate_reference_to_wrf_grid(era5_selected, ds_wrf)
    return (
        _spatial_mean_timeseries(wrf_selected),
        _spatial_mean_timeseries(era5_aligned),
        {
            "matched_time_steps": len(time_pairs),
            "spatial_alignment": "era5_interpolated_to_wrf_grid",
        },
    )


def _rotate_wrf_wind_to_earth(
    ds_wrf: xr.Dataset,
    u_grid: xr.DataArray,
    v_grid: xr.DataArray,
    wrf_indices: list[int],
) -> tuple[xr.DataArray, xr.DataArray, bool]:
    """使用 WRF 的地图旋转角把网格相对风转换为地理东/北向风。"""
    cos_name = _find_var(ds_wrf, ["COSALPHA"])
    sin_name = _find_var(ds_wrf, ["SINALPHA"])
    if not cos_name or not sin_name:
        return u_grid, v_grid, False

    cosalpha = _select_time_indices(ds_wrf[cos_name], wrf_indices)
    sinalpha = _select_time_indices(ds_wrf[sin_name], wrf_indices)
    u_earth = u_grid * cosalpha - v_grid * sinalpha
    v_earth = v_grid * cosalpha + u_grid * sinalpha
    return u_earth, v_earth, True


def _find_dim_name(da: xr.DataArray | xr.Dataset,
                   candidates: list[str]) -> str | None:
    for name in candidates:
        if name in da.dims:
            return name
    return None


# ── 诊断环境变量 ──


def _pressure_to_height(levels_hPa: np.ndarray) -> np.ndarray:
    """将气压层 (hPa) 转换为近似高度 (m)."""
    p_pa = levels_hPa * 100.0
    # 简化的压高公式: h ≈ 8430 * log(1000/p)
    h = 8430 * np.log(100000.0 / p_pa)
    return h


# ── 统计函数 ──────────────────────────────────────────────────────────────


def _mae(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.nanmean(np.abs(a - b)))


def _rmse(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.sqrt(np.nanmean((a - b) ** 2)))


def _bias(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.nanmean(a - b))


def _correlation(a: np.ndarray, b: np.ndarray) -> float:
    from scipy.stats import pearsonr
    mask = ~(np.isnan(a) | np.isnan(b))
    if np.sum(mask) < 3:
        return float("nan")
    r, _ = pearsonr(a[mask], b[mask])
    return float(r)


def _wd_mae(u_sim, v_sim, u_obs, v_obs) -> float:
    """按气象学“风来自方向”计算圆形平均绝对误差 (°)。"""
    wd_sim = (np.degrees(np.arctan2(-u_sim, -v_sim)) + 360) % 360
    wd_obs = (np.degrees(np.arctan2(-u_obs, -v_obs)) + 360) % 360
    diff = np.abs((wd_sim - wd_obs + 180) % 360 - 180)
    return float(np.nanmean(diff))


# ── 阈值逻辑 ──


def _apply_thresholds(value: float,
                      threshold: tuple[float, float]) -> tuple[str, str]:
    """应用阈值, 返回 (plausibility, message)。

    Args:
        value: 指标值
        threshold: (plausible_max, questionable_max)

    Returns:
        (plausibility, message)
    """
    plausible_max, questionable_max = threshold
    if value <= plausible_max:
        return "plausible", f"正常 (≤{plausible_max})"
    elif value <= questionable_max:
        return "questionable", f"偏高 ({plausible_max}-{questionable_max})"
    else:
        return "implausible", f"异常 (>{questionable_max})"


# ── 结果构建 ──────────────────────────────────────────────────────────────


def _l3_result(
    check_name: str,
    plausibility: str,
    message: str,
    metrics: dict,
    details: dict | None = None,
) -> dict:
    """构造 L3 检查结果条目。"""
    passed_map = {
        "plausible": True,
        "questionable": True,
        "implausible": False,
        "scale_mismatch": False,
        "inconclusive": False,
    }
    return {
        "check_name": check_name,
        "passed": passed_map.get(plausibility, True),
        "plausibility": plausibility,
        "message": message,
        "metrics": metrics,
        "details": details or {},
    }


# ── ds_vars 兼容性包装 ──


def ds_vars(ds: xr.Dataset, candidates: list[str]) -> list[str]:
    """ds.variables 兼容性语法糖, 返回存在的变量名列表。"""
    return [c for c in candidates if c in ds.variables]
