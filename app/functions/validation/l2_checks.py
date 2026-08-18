"""Level 2 物理合理性验证 — 检查模拟输出的物理合理性。

所有检查在本地执行 (xarray 打开已下载的 NetCDF 文件)。
结果使用三级判定: plausible / questionable / implausible。

可用检查:
  - profiles:   垂直剖面检查（位温梯度、风速剖面、温度递减率）
  - fluxes:     地表通量方向检查（感热通量符号与量级）
  - turbulence: TKE 量级和剖面检查

不覆盖场景:
  - 降水 — 非普适（LES 常不跑 moist），归属 L3
  - 水汽 — 依赖于 cloud_physics 开关，归属 L3
  - PBL 高度 — 非直接输出，需额外计算，归属 L3
  - ERA5/观测对比 — 需要外部数据，归属 L3
"""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re

import numpy as np
import xarray as xr


# 去掉 \\?\ 长路径前缀，还原普通路径（仅用于展示/返回）。
def _plain_path(path: Path) -> Path:
    text = str(path)
    if text.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + text[len("\\\\?\\UNC\\"):])
    if text.startswith("\\\\?\\"):
        return Path(text[4:])
    return path


# ── 物理常量 ──────────────────────────────────────────────────────────────────

# 干绝热递减率: g/cp = 9.76 K/km
DRY_ADIABATIC_LAPSE_RATE = 9.8e-3  # K/m
# 对流层平均递减率 (ISA 标准大气)
TROPOSPHERIC_LAPSE_RATE = 6.5e-3  # K/m
# 对流层递减率允许范围
LAPSE_RATE_RANGE = (4.0e-3, 8.0e-3)  # K/m

GRAVITY = 9.81    # m/s²
CP_DRY = 1004.0   # J/(kg·K)

# TKE 量级参考 (m²/s²)
TKE_SURFACE_MAX = (0.1, 5.0)   # 近地表合理范围

# 感热通量参考 (W/m²)
SHF_UPWARD_MIN = 0    # 白天向上通量 >= 0


# ── 小工具 ────────────────────────────────────────────────────────────────────


def _find_var(ds: xr.Dataset, candidates: list[str]) -> str | None:
    """在数据集中查找第一个存在的变量名。"""
    for name in candidates:
        if name in ds.variables:
            return name
    return None


def _find_dim(da: xr.DataArray, candidates: list[str]) -> str | None:
    """在 DataArray 中查找第一个匹配的维度名。"""
    for name in candidates:
        if name in da.dims:
            return name
    return None


# ── 检查函数 ──────────────────────────────────────────────────────────────────


def _check_profiles(ds: xr.Dataset, stage: str) -> dict:
    """垂直剖面检查。

    PALM:
      - 位温 (theta) 垂直梯度：稳定层应随高度递增
      - 风速 (u, v) 剖面：近地面平滑过渡

    WRF:
      - 温度递减率 dT/dz ≈ 6.5 K/km
    """
    if stage == "palm":
        return _check_palm_profiles(ds)
    return _check_wrf_profiles(ds)


def _check_palm_profiles(ds: xr.Dataset) -> dict:
    issues: list[str] = []
    vertical_dims = ("z", "zu", "zw", "nz", "zu_3d", "zw_3d")

    # ── 1. 位温梯度 ──
    theta_var = _find_var(ds, ["theta", "pt", "THETA", "PT"])
    if theta_var:
        theta = ds[theta_var]
        horiz_dims = [d for d in theta.dims if d not in vertical_dims]
        theta_mean = theta.mean(dim=horiz_dims) if horiz_dims else theta.isel(**{d: 0 for d in theta.dims if d != "z"})

        z_dim = _find_dim(theta_mean, list(vertical_dims))
        if z_dim:
            grad = np.gradient(theta_mean.values)
            neg_grad = int(np.sum(grad < -0.1))
            if neg_grad > 0:
                issues.append(f"发现 {neg_grad} 层逆温 (位温梯度 < -0.1 K/层)")

    # ── 2. 风速剖面 ──
    u_var = _find_var(ds, ["u", "U"])
    v_var = _find_var(ds, ["v", "V"])
    if u_var and v_var:
        u, v = ds[u_var], ds[v_var]
        horiz_dims_u = [d for d in u.dims if d not in vertical_dims]
        horiz_dims_v = [d for d in v.dims if d not in vertical_dims]
        u_profile = u.mean(dim=horiz_dims_u) if horiz_dims_u else u
        v_profile = v.mean(dim=horiz_dims_v) if horiz_dims_v else v
        u_values = np.asarray(u_profile.values).ravel()
        v_values = np.asarray(v_profile.values).ravel()
        min_len = min(len(u_values), len(v_values))
        wspd_values = np.sqrt(u_values[:min_len] ** 2 + v_values[:min_len] ** 2)
        z_dim_s = _find_dim(u_profile, list(vertical_dims))
        if z_dim_s:
            surface_wspd = float(wspd_values[0])
            max_wspd = float(np.nanmax(wspd_values))
            if max_wspd > 50:
                issues.append(f"高空风速极大: {max_wspd:.1f} m/s")
            if surface_wspd < 0.01 and max_wspd > 1:
                issues.append(f"近地表风速异常低: {surface_wspd:.3f} m/s")

    # ── 判定 ──
    if not issues:
        return _l2_result("profiles", "plausible", "垂直剖面正常: 位温梯度和风速符合物理预期")
    return _l2_result("profiles", "questionable" if len(issues) <= 2 else "implausible",
                      "; ".join(issues), details={"issues": issues})


def _check_wrf_profiles(ds: xr.Dataset) -> dict:
    issues: list[str] = []
    details: dict = {}

    t_var = _find_var(ds, ["T", "t"])
    ph_var = _find_var(ds, ["PH", "ph"])
    phb_var = _find_var(ds, ["PHB", "phb"])

    if t_var and ph_var and phb_var:
        ph, phb = ds[ph_var], ds[phb_var]
        z_stag = (ph + phb) / GRAVITY  # m, on staggered levels

        # 平均到 unstaggered levels (stay in xarray land for dim-safe averaging)
        if "bottom_top_stag" in z_stag.dims:
            z_da = 0.5 * (z_stag.isel(bottom_top_stag=slice(1, None))
                          + z_stag.isel(bottom_top_stag=slice(0, -1)))
        else:
            z_da = z_stag

        # 水平平均 (使用 xarray dim name, 避免 numpy axis index 漂移)
        horiz_dims_wrf = ("south_north", "south_north_stag", "west_east", "west_east_stag")
        for d in horiz_dims_wrf:
            if d in z_da.dims:
                z_da = z_da.mean(dim=d)
        z = z_da.values

        # 取中间时间步
        time_dim = _find_dim(ds[t_var], ["Time", "time"])
        theta = ds[t_var] + 300  # 实际位温
        theta_slice = theta.isel({time_dim: theta.sizes[time_dim] // 2}) if time_dim else theta

        # 取水平平均
        for d in ("south_north", "west_east"):
            if d in theta_slice.dims:
                theta_slice = theta_slice.mean(dim=d)

        z_vals = np.asarray(z).ravel()
        theta_vals = theta_slice.values.ravel()

        # 确保高度递增
        if z_vals[0] > z_vals[-1]:
            z_vals = z_vals[::-1]
            theta_vals = theta_vals[::-1]

        # 过滤无效
        valid = ~(np.isnan(z_vals) | np.isnan(theta_vals) | (z_vals < 0))
        z_vals, theta_vals = z_vals[valid], theta_vals[valid]

        if len(z_vals) >= 3:
            coeffs = np.polyfit(z_vals, theta_vals, 1)
            dtheta_dz = float(coeffs[0])  # K/m, potential temperature gradient
            # 环境递减率 = 干绝热递减率 - 位温梯度
            # dT_actual/dz = dtheta/dz - Γ_d  → Γ = -dT_actual/dz = Γ_d - dtheta/dz
            lapse_rate = DRY_ADIABATIC_LAPSE_RATE - dtheta_dz  # K/m
            details["lapse_rate_K_per_km"] = round(lapse_rate * 1e3, 2)

            if not (LAPSE_RATE_RANGE[0] <= lapse_rate <= LAPSE_RATE_RANGE[1]):
                if lapse_rate < 0:
                    issues.append(f"温度递减率为负 (逆温): {lapse_rate*1e3:.2f} K/km")
                elif lapse_rate < LAPSE_RATE_RANGE[0]:
                    issues.append(f"温度递减率偏低: {lapse_rate*1e3:.2f} K/km  (参考 4-8)")
                else:
                    issues.append(f"温度递减率偏高: {lapse_rate*1e3:.2f} K/km  (参考 4-8)")
        else:
            issues.append(f"有效垂直层不足 ({len(z_vals)}), 无法计算递减率")
    else:
        missing = [n for n, v in [("T", t_var), ("PH", ph_var), ("PHB", phb_var)] if not v]
        issues.append(f"缺少计算温度递减率所需变量: {missing}")

    if not issues:
        return _l2_result("profiles", "plausible", "温度垂直剖面正常", details=details)
    return _l2_result("profiles", "questionable" if len(issues) <= 2 else "implausible",
                      "; ".join(issues), details={"issues": issues, **details})


def _check_fluxes(ds: xr.Dataset, stage: str) -> dict:
    """地表通量方向检查。

    PALM: shf / shf_av (感热通量)
    WRF:  HFX (感热通量)
    """
    issues: list[str] = []
    details: dict = {}

    shf_var = _find_var(ds, ["shf", "SHF", "shf_av", "SHF_AV"]) if stage == "palm" \
        else _find_var(ds, ["HFX", "hfx"])

    if shf_var:
        shf = ds[shf_var]
        # 取水平 + 时间平均
        avg_dims = [d for d in shf.dims if d not in ("z", "zu", "zw", "nz")]
        shf_mean = shf.mean(dim=avg_dims) if avg_dims else shf

        shf_val = float(shf_mean.values)

        details["shf_mean_W/m2"] = round(shf_val, 2)
        if shf_val >= 10:
            msg = f"感热通量向上: {shf_val:.1f} W/m²"
        elif shf_val >= 0:
            msg = f"感热通量近零: {shf_val:.1f} W/m²"
        elif shf_val >= -50:
            msg = f"感热通量向下: {shf_val:.1f} W/m²"
        else:
            msg = f"感热通量强向下: {shf_val:.1f} W/m²"
            issues.append(msg)

        if not issues:
            return _l2_result("fluxes", "plausible", msg, details=details)
    else:
        if stage == "palm":
            return _l2_result("fluxes", "questionable", "未输出感热通量变量 (PALM: shf/shf_av)，无法做通量方向检查", details={})
        issues.append("未找到感热通量变量 (PALM: shf, WRF: HFX)")

    return _l2_result("fluxes", "implausible", "; ".join(issues), details=details)


def _check_turbulence(ds: xr.Dataset, stage: str) -> dict:
    """TKE 量级和剖面检查。"""
    issues: list[str] = []
    details: dict = {}

    tke_var = _find_var(ds, ["e", "tke", "E", "TKE", "tke_av", "TKE_AV"])
    if tke_var:
        tke = ds[tke_var]

        # 水平 + 时间平均
        avg_dims = [d for d in tke.dims if d not in ("z", "zu", "zw", "nz")]
        tke_mean = tke.mean(dim=avg_dims) if avg_dims else tke

        tke_max = float(tke_mean.max().values)
        tke_min = float(tke_mean.min().values)
        tke_avg = float(tke_mean.mean().values)
        details.update(tke_max=round(tke_max, 3), tke_min=round(tke_min, 3), tke_avg=round(tke_avg, 3))

        # 量级检查
        if tke_max > TKE_SURFACE_MAX[1]:
            issues.append(f"TKE 最大值异常: {tke_max:.3f} m²/s²  (> {TKE_SURFACE_MAX[1]})")

        # 剖面检查: 近地表应最大
        z_dim = _find_dim(tke_mean, ["z", "zu", "zw"])
        if z_dim and len(tke_mean) >= 3:
            profile = tke_mean.values
            if profile[-1] > 2 * profile[0] and profile[-1] > 0.1:
                issues.append(f"TKE 剖面异常: 高空 ({profile[-1]:.3f}) > 近地表 ({profile[0]:.3f})")
    else:
        issues.append("未找到 TKE 变量 (e/tke)")

    if not issues:
        return _l2_result("turbulence", "plausible", "TKE 量级正常", details=details)
    return _l2_result("turbulence", "questionable" if len(issues) <= 2 else "implausible",
                      "; ".join(issues), details={"issues": issues, **details})


def _check_surface_fields(ds: xr.Dataset, stage: str) -> dict:
    """检查 WRF 近地面基础场，覆盖温度、风、气压、PBLH 和累计降水。"""
    if stage != "wrf":
        return _l2_result(
            "surface_fields",
            "questionable",
            "surface_fields 当前仅用于 WRF 输出",
        )

    issues: list[str] = []
    warnings: list[str] = []
    details: dict = {}

    def _finite_range(name: str) -> tuple[float, float] | None:
        if name not in ds.variables:
            return None
        values = np.asarray(ds[name].values)
        finite = values[np.isfinite(values)]
        if finite.size == 0:
            issues.append(f"{name} 没有有限值")
            return None
        return float(np.min(finite)), float(np.max(finite))

    t2_range = _finite_range("T2")
    if t2_range is None:
        issues.append("缺少 T2")
    else:
        t2_min, t2_max = t2_range
        if t2_min > 150:
            t2_min -= 273.15
            t2_max -= 273.15
        details["T2_C"] = [round(t2_min, 2), round(t2_max, 2)]
        if t2_min < -50 or t2_max > 60:
            issues.append(f"T2 超出合理范围: {t2_min:.1f}~{t2_max:.1f}°C")

    if "U10" not in ds.variables or "V10" not in ds.variables:
        issues.append("缺少 U10/V10")
    else:
        wind_speed = np.hypot(ds["U10"].values, ds["V10"].values)
        finite_wind = wind_speed[np.isfinite(wind_speed)]
        if finite_wind.size == 0:
            issues.append("10m 风速没有有限值")
        else:
            wind_max = float(np.max(finite_wind))
            details["wind_speed_max_m_s"] = round(wind_max, 2)
            if wind_max > 100:
                issues.append(f"10m 风速异常: {wind_max:.1f} m/s")

    psfc_range = _finite_range("PSFC")
    if psfc_range is None:
        issues.append("缺少 PSFC")
    else:
        details["PSFC_Pa"] = [round(psfc_range[0], 1), round(psfc_range[1], 1)]
        if psfc_range[0] < 30000 or psfc_range[1] > 110000:
            issues.append(
                f"PSFC 超出合理范围: {psfc_range[0]:.0f}~{psfc_range[1]:.0f} Pa"
            )

    pblh_range = _finite_range("PBLH")
    if pblh_range is None:
        warnings.append("缺少 PBLH，未执行边界层高度检查")
    else:
        details["PBLH_m"] = [round(pblh_range[0], 2), round(pblh_range[1], 2)]
        if pblh_range[0] < 0:
            issues.append(f"PBLH 出现负值: {pblh_range[0]:.2f} m")
        elif pblh_range[1] <= 0:
            warnings.append("PBLH 在该样本中全为 0，可能是初始时刻")

    rain_vars = [name for name in ("RAINC", "RAINNC") if name in ds.variables]
    if not rain_vars:
        warnings.append("缺少 RAINC/RAINNC，未执行累计降水检查")
    else:
        rain = sum(np.asarray(ds[name].values) for name in rain_vars)
        finite_rain = rain[np.isfinite(rain)]
        if finite_rain.size == 0:
            issues.append("累计降水没有有限值")
        else:
            rain_min = float(np.min(finite_rain))
            rain_max = float(np.max(finite_rain))
            details["accumulated_rain_mm"] = [round(rain_min, 5), round(rain_max, 2)]
            if rain_min < -1e-4:
                issues.append(f"累计降水出现负值: {rain_min:.5f} mm")

    if issues:
        return _l2_result(
            "surface_fields",
            "implausible",
            "; ".join(issues),
            details={"issues": issues, "warnings": warnings, **details},
        )
    if warnings:
        return _l2_result(
            "surface_fields",
            "questionable",
            "; ".join(warnings),
            details={"warnings": warnings, **details},
        )
    return _l2_result(
        "surface_fields",
        "plausible",
        "近地面温度、风速、气压、PBLH 和累计降水均在合理范围",
        details=details,
    )


# ── 结果构建辅助 ──────────────────────────────────────────────────────────────


def _l2_result(check_name: str, plausibility: str, message: str,
               details: dict | None = None) -> dict:
    """构造 L2 检查结果条目。

    plausibility → passed 映射:
      plausible    → True
      questionable → True  (有 warning 但不阻断)
      implausible  → False (阻断)
    """
    passed_map = {"plausible": True, "questionable": True, "implausible": False}
    return {
        "check_name": check_name,
        "passed": passed_map.get(plausibility, True),
        "plausibility": plausibility,
        "message": message,
        "details": details or {},
    }


# ── L2 检查调度器 ─────────────────────────────────────────────────────────────


_CHECK_MAP = {
    "surface_fields": _check_surface_fields,
    "profiles": _check_profiles,
    "fluxes": _check_fluxes,
    "turbulence": _check_turbulence,
}


def _evenly_spaced_samples(paths: list[Path], sample_count: int) -> list[Path]:
    """从一个有序时序中均匀选择代表文件，始终包含首尾。"""
    ordered = sorted(dict.fromkeys(paths))
    if len(ordered) <= sample_count:
        return ordered
    if sample_count <= 1:
        return [ordered[len(ordered) // 2]]
    indices = {
        round(index * (len(ordered) - 1) / (sample_count - 1))
        for index in range(sample_count)
    }
    return [ordered[index] for index in sorted(indices)]


def _resolve_l2_files(
    local_path: str | list[str],
    stage: str,
    stage_config: dict,
) -> list[Path]:
    """将单文件、文件列表或目录解析为本次 L2 使用的代表样本。"""
    from app.common.artifact import _filesystem_path

    local_config = stage_config.get("local", {})
    sample_count = max(1, int(local_config.get("sample_count_per_domain") or 5))

    if isinstance(local_path, list):
        return sorted(
            dict.fromkeys(_filesystem_path(Path(item)) for item in local_path if item)
        )

    source = _filesystem_path(Path(local_path))
    if source.is_file():
        return [source]
    if not source.is_dir():
        return []

    if stage != "wrf":
        return _evenly_spaced_samples(
            [path for path in source.rglob("*.nc") if path.is_file()],
            sample_count,
        )

    requested_domain = int(local_config.get("domain") or 0)
    domain_pattern = re.compile(r"^wrfout_d(?P<domain>\d{2})_")
    files_by_domain: dict[int, list[Path]] = defaultdict(list)
    for path in source.rglob("wrfout_d??_*"):
        match = domain_pattern.match(path.name)
        if not path.is_file() or not match:
            continue
        domain = int(match.group("domain"))
        if requested_domain and domain != requested_domain:
            continue
        files_by_domain[domain].append(path)

    selected: list[Path] = []
    for domain_files in files_by_domain.values():
        selected.extend(_evenly_spaced_samples(domain_files, sample_count))
    return sorted(selected)


def _aggregate_l2_results(
    sample_files: list[Path],
    sample_results: list[tuple[Path, list[dict]]],
    checks: list[str],
) -> list[dict]:
    """按检查项汇总多个样本，任一 implausible 都会阻断总体 L2。"""
    severity = {"plausible": 0, "questionable": 1, "implausible": 2}
    aggregated: list[dict] = []
    for check_name in checks:
        entries = []
        for path, results in sample_results:
            result = next(
                (item for item in results if item.get("check_name") == check_name),
                _l2_result(check_name, "implausible", "检查器没有返回结果"),
            )
            entries.append({
                "file": str(_plain_path(path)),
                "plausibility": result.get("plausibility", "implausible"),
                "passed": bool(result.get("passed", False)),
                "message": result.get("message", ""),
                "details": result.get("details", {}),
            })

        counts = {
            label: sum(1 for item in entries if item["plausibility"] == label)
            for label in severity
        }
        worst = max(
            (item["plausibility"] for item in entries),
            key=lambda label: severity.get(label, 2),
            default="implausible",
        )
        notable = [
            f"{Path(item['file']).name}: {item['message']}"
            for item in entries
            if item["plausibility"] != "plausible"
        ]
        message = (
            f"{len(entries)} 个样本：{counts['plausible']} plausible，"
            f"{counts['questionable']} questionable，"
            f"{counts['implausible']} implausible"
        )
        if notable:
            message += "；" + "；".join(notable[:3])
        aggregated.append(_l2_result(
            check_name,
            worst,
            message,
            details={
                "sample_count": len(entries),
                "sample_files": [str(path) for path in sample_files],
                "counts": counts,
                "sample_results": entries,
            },
        ))
    return aggregated


def run_l2_checks(
    local_path: str | list[str],
    stage: str,
    stage_config: dict,
    checks: list[str] | None = None,
) -> list[dict]:
    """L2 检查调度器 — 按需执行物理合理性检查。

    Args:
        local_path: NetCDF 文件、文件列表或输出目录
        stage: "wrf" | "palm"
        stage_config: 阶段配置
        checks: 要执行的检查列表 (默认全部)

    Returns:
        [{check_name, passed, plausibility, message, details}, ...]
    """
    if not checks:
        checks = (
            ["surface_fields", "profiles", "fluxes", "turbulence"]
            if stage == "wrf"
            else ["profiles", "fluxes", "turbulence"]
        )

    sample_files = _resolve_l2_files(local_path, stage, stage_config)
    if not sample_files:
        return [
            _l2_result(
                check_name,
                "implausible",
                "没有找到可用于 L2 的本地 NetCDF 输出文件",
            )
            for check_name in checks
        ]

    sample_results: list[tuple[Path, list[dict]]] = []
    for path in sample_files:
        try:
            dataset = xr.open_dataset(path)
        except Exception as exc:
            sample_results.append((path, [
                _l2_result(
                    check_name,
                    "implausible",
                    f"无法打开文件: {exc}",
                    details={"error": str(exc)},
                )
                for check_name in checks
            ]))
            continue

        results: list[dict] = []
        try:
            for check_name in checks:
                check = _CHECK_MAP.get(check_name)
                if check is None:
                    results.append(_l2_result(
                        check_name,
                        "implausible",
                        f"未知检查项: {check_name}",
                    ))
                    continue
                try:
                    results.append(check(dataset, stage))
                except Exception as exc:
                    results.append(_l2_result(
                        check_name,
                        "implausible",
                        f"检查执行异常: {exc}",
                        details={"error": str(exc)},
                    ))
        finally:
            dataset.close()
        sample_results.append((path, results))

    return _aggregate_l2_results(sample_files, sample_results, checks)
