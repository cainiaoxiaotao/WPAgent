"""从 met_em NetCDF 提取气压并插值到观测高度。

WPS metgrid 输出的 met_em 文件包含 3D 气压 (PRES) 和位势高度 (GHT)，
可用于将观测高度处的气压值插值出来，供 WRF OBS_DOMAIN 使用。

用法:
    pres_hpa, meta = interp_pressure_at_station(met_em_dir, domain, lat, lon, obs_heights_msl)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np

_MISSING = -888888.0


def interp_pressure_at_station(
    met_em_dir: str,
    domain: int,
    station_lat: float,
    station_lon: float,
    obs_heights_msl: list[float] | np.ndarray,
) -> tuple[np.ndarray, dict[str, Any]]:
    """在站点位置提取 met_em 气压廓线并插值到观测高度。

    Args:
        met_em_dir: 包含 met_em.d0X 文件的目录
        domain: WRF 域编号 (1, 2, ...)
        station_lat: 站点纬度
        station_lon: 站点经度
        obs_heights_msl: 观测高度 (m MSL)

    Returns:
        (pressure_hpa, metadata):
        - pressure_hpa: 各观测高度处的气压 (hPa)，超出范围处为 _MISSING
        - metadata: dict 含最近网格点信息

    Raises:
        FileNotFoundError: 未找到 met_em 文件
        ImportError: xarray/netCDF4 未安装
        ValueError: 无有效气压数据
    """
    try:
        import xarray as xr
    except ImportError:
        raise ImportError("需要 xarray + netCDF4 读取 met_em: pip install xarray netcdf4")

    met_dir = Path(met_em_dir)
    files = sorted(met_dir.glob(f"met_em.d0{domain}.*"))
    if not files:
        raise FileNotFoundError(f"未找到 met_em.d0{domain} 文件: {met_em_dir}")

    ds = xr.open_dataset(str(files[0]))

    lat_2d = ds.get("XLAT_M", ds.get("XLAT"))
    lon_2d = ds.get("XLONG_M", ds.get("XLONG"))
    if lat_2d is None or lon_2d is None:
        ds.close()
        raise ValueError("met_em 文件中未找到 XLAT/XLONG")

    lat_v = lat_2d.values
    lon_v = lon_2d.values
    if lat_v.ndim == 3:
        lat_v = lat_v[0]
        lon_v = lon_v[0]

    dist = (lat_v - station_lat) ** 2 + (lon_v - station_lon) ** 2
    j, i = np.unravel_index(dist.argmin(), dist.shape)

    if "PRES" not in ds:
        ds.close()
        raise ValueError("met_em 文件中未找到 PRES 变量")

    pres = ds["PRES"].values
    if pres.ndim == 4:
        pres_profile = pres[0, :, j, i]
    else:
        pres_profile = pres[:, j, i]
    pres_hpa = pres_profile / 100.0

    # 位势高度
    if "GHT" in ds:
        ght = ds["GHT"].values
        if ght.ndim == 4:
            hgt_profile = ght[0, :, j, i]
        elif ght.ndim == 3:
            # 2D surface GHT: (Time, y, x) — 无垂直维度
            # 用静力平衡/压高公式从 PRES 重建各层高度
            surface_hgt = float(ght[0, j, i])

            # Hypsometric equation: Δz = (R_d/g) × T_v × ln(p_bot/p_top)
            R_d = 287.058    # J/(kg·K)
            g = 9.80665      # m/s²

            # 尝试获取温度。met_em 中 TT 是扰动位温 (θ' = θ - 300)
            if "TT" in ds:
                tt = ds["TT"].values
                if tt.ndim == 4:
                    t_profile = tt[0, :, j, i] + 300.0
                else:
                    t_profile = tt[:, j, i] + 300.0
            else:
                t_profile = np.full(len(pres_profile), 288.0)

            nlev = len(pres_profile)
            hgt_profile = np.zeros(nlev, dtype=float)
            hgt_profile[0] = surface_hgt
            for k in range(1, nlev):
                p_bot = pres_profile[k - 1]  # Pa, 下层（高压）
                p_top = pres_profile[k]      # Pa, 上层（低压）
                t_mean = (t_profile[k - 1] + t_profile[k]) / 2.0
                dz = (R_d / g) * t_mean * np.log(p_bot / p_top)
                hgt_profile[k] = hgt_profile[k - 1] + max(dz, 0.0)
        else:
            hgt_profile = ght[:, j, i]
    else:
        hgt_profile = np.arange(len(pres_hpa), dtype=float) * 200.0

    ds.close()

    # 插值到观测高度
    obs_arr = np.asarray(obs_heights_msl, dtype=float)
    result = np.full_like(obs_arr, _MISSING)

    sort_idx = np.argsort(hgt_profile)
    mh = hgt_profile[sort_idx]
    mp = pres_hpa[sort_idx]

    hmin, hmax = float(mh[0]), float(mh[-1])

    for k, h in enumerate(obs_arr):
        if hmin <= h <= hmax:
            result[k] = float(np.interp(h, mh, mp))

    metadata = {
        "station_lat": station_lat,
        "station_lon": station_lon,
        "nearest_grid_lat": float(lat_v[j, i]),
        "nearest_grid_lon": float(lon_v[j, i]),
        "grid_i": int(i),
        "grid_j": int(j),
        "distance_deg": float(np.sqrt(dist[j, i])),
        "model_levels": len(pres_hpa),
        "model_top_hpa": float(pres_hpa[-1]),
        "surface_pressure_hpa": float(pres_hpa[0]),
        "met_em_file": files[0].name,
        "n_obs": len(obs_arr),
        "n_interpolated": int(np.sum(result != _MISSING)),
    }

    return result, metadata
