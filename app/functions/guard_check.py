"""guard_check — Step 3: Hard-constraint safety checks on WRF output.

Auto-rejects violations that are always wrong (CFL, NaN, crash).
Soft issues are submitted to Claude for judgment.
"""

from __future__ import annotations

from typing import Any
import numpy as np

# ── Hard constraints (auto-fix) ─────────────────────────────────────────

def check_guard(metrics: dict, namelist: dict) -> dict:
    """Run all guard checks on extracted metrics.

    Returns:
        {"passed": bool, "hard_failures": [...], "soft_warnings": [...],
         "auto_fixes": [...], "claude_questions": [...]}
    """
    failures: list[dict] = []
    warnings: list[dict] = []
    fixes: list[dict] = []
    questions: list[dict] = []

    _check_wrf_success(metrics, failures)
    _check_nan(metrics, failures)
    _check_cfl(metrics, failures, fixes)
    _check_physical_bounds(metrics, failures)
    _check_domain_readable(metrics, warnings)
    _check_t2_deviation(metrics, questions)

    return {
        "passed": len(failures) == 0,
        "hard_failures": failures,
        "soft_warnings": warnings,
        "auto_fixes": fixes,
        "claude_questions": questions,
    }


# ── individual checks ───────────────────────────────────────────────────

def _check_wrf_success(metrics: dict, failures: list):
    log = metrics.get("wrf_log", {})
    if not log.get("success"):
        failures.append({
            "type": "wrf_crashed",
            "severity": "critical",
            "detail": "WRF did not complete successfully",
            "action": "Check rsl.error.0000 for FATAL errors",
        })


def _check_nan(metrics: dict, failures: list):
    for dkey, drep in metrics.get("domains", {}).items():
        if not drep.get("readable"):
            continue
        total_nan = drep.get("total_nan_cells", 0)
        if total_nan > 0:
            failures.append({
                "type": "nan_values",
                "severity": "critical",
                "domain": dkey,
                "detail": f"{total_nan} NaN cells detected",
                "action": "Check input data (met_em) and physics configuration",
            })


def _check_cfl(metrics: dict, failures: list, fixes: list):
    log = metrics.get("wrf_log", {})
    cfl = log.get("cfl_count", 0)
    if cfl > 0:
        # Get current time_step
        nl = metrics.get("namelist_summary", {})
        ts = int(nl.get("time_step", 60))
        new_ts = max(1, int(ts * 0.7))
        failures.append({
            "type": "cfl_violation",
            "severity": "high",
            "detail": f"{cfl} CFL errors detected",
        })
        fixes.append({
            "type": "auto_fix",
            "param": "time_step",
            "old_value": ts,
            "new_value": new_ts,
            "reason": f"CFL instability: reduce time_step from {ts} to {new_ts}",
        })


def _check_physical_bounds(metrics: dict, failures: list):
    for dkey, drep in metrics.get("domains", {}).items():
        surface = drep.get("surface", {})
        t2 = surface.get("T2", {})
        if t2:
            if t2.get("min", 300) < 150:
                failures.append({
                    "type": "non_physical_T2",
                    "severity": "critical",
                    "domain": dkey,
                    "detail": f"T2 min = {t2['min']}K (below 150K)",
                })
            if t2.get("max", 200) > 360:
                failures.append({
                    "type": "non_physical_T2",
                    "severity": "critical",
                    "domain": dkey,
                    "detail": f"T2 max = {t2['max']}K (above 360K)",
                })


def _check_domain_readable(metrics: dict, warnings: list):
    for dkey, drep in metrics.get("domains", {}).items():
        if not drep.get("readable"):
            warnings.append({
                "type": "domain_unreadable",
                "domain": dkey,
                "detail": f"Domain {dkey} wrfout is unreadable",
            })


def _check_t2_deviation(metrics: dict, questions: list):
    """Flag large T2 deviations for Claude to review."""
    for dkey, drep in metrics.get("domains", {}).items():
        surface = drep.get("surface", {})
        t2 = surface.get("T2", {})
        if t2 and abs(t2.get("mean", 270) - 270) > 10:
            questions.append({
                "type": "large_t2_deviation",
                "domain": dkey,
                "detail": f"T2 mean = {t2['mean']}K (deviates >10K from 270K reference)",
                "ask_claude": "Is this deviation expected for this location/season?",
            })


# ── PALM 护栏检查 ─────────────────────────────────────────────────────────


def check_guard_palm(trial_dir: str) -> dict:
    """对 PALM 模拟输出执行护栏检查。

    直接扫描 PALM 输出目录（不需要 extract_metrics），检查：
    - 输出文件存在且可读
    - NaN 检测
    - 日志中有无致命错误
    - 关键变量物理范围（theta, u, v, w 等）
    """
    from pathlib import Path
    from app.common.artifact import _filesystem_path
    td = Path(trial_dir)
    palm_out = td / "palm_output"
    fs_td = _filesystem_path(td)
    fs_palm_out = _filesystem_path(palm_out)
    failures: list[dict] = []
    warnings: list[dict] = []
    fixes: list[dict] = []
    questions: list[dict] = []

    # ── 检查输出目录 ─────────────────────────────────────────────
    if not fs_palm_out.exists():
        failures.append({
            "type": "palm_output_missing",
            "severity": "critical",
            "detail": f"PALM 输出目录不存在: {palm_out}",
        })
        return {
            "passed": False, "hard_failures": failures,
            "soft_warnings": warnings, "auto_fixes": fixes,
            "claude_questions": questions,
        }

    nc_files = sorted(fs_palm_out.glob("*.nc"))
    if not nc_files:
        failures.append({
            "type": "palm_output_empty",
            "severity": "critical",
            "detail": "PALM 输出目录下无 .nc 文件",
        })
        return {
            "passed": False, "hard_failures": failures,
            "soft_warnings": warnings, "auto_fixes": fixes,
            "claude_questions": questions,
        }

    # ── 日志检查 ────────────────────────────────────────────────
    log_files = sorted(fs_td.glob("*.log")) + sorted(fs_td.glob("PALM*"))
    palm_log = None
    for lf in log_files:
        try:
            txt = lf.read_text(encoding="utf-8", errors="replace")
            if "FATAL" in txt or "ERROR" in txt:
                # 找最后出现的 FATAL/ERROR 行
                for line in txt.splitlines():
                    if "FATAL" in line.upper() or "ERROR" in line.upper():
                        failures.append({
                            "type": "palm_log_error",
                            "severity": "high",
                            "detail": f"[{lf.name}] {line.strip()[:120]}",
                        })
                        break
            if "SUCCESS" in txt or "finished" in txt.lower():
                pass  # 正常结束
            elif not palm_log:
                palm_log = lf.name
        except Exception:
            pass

    # ── NaN / 全零检查 ───────────────────────────────────────────
    import xarray as xr
    nan_detected = False
    for ncf in nc_files:
        try:
            ds = xr.open_dataset(str(ncf), engine="netcdf4")
            for v in ds.data_vars:
                arr = ds[v].values
                nan_count = int(arr.size - arr[~np.isnan(arr)].size) if hasattr(arr, "size") else 0
                if nan_count > 0:
                    nan_detected = True
                    failures.append({
                        "type": "nan_values",
                        "severity": "critical",
                        "file": ncf.name,
                        "variable": v,
                        "detail": f"{nan_count} NaN cells in {v}",
                    })
                    break
            ds.close()
        except Exception as e:
            warnings.append({
                "type": "file_unreadable",
                "file": ncf.name,
                "detail": str(e)[:80],
            })

    # ── 关键变量物理范围检查 ──────────────────────────────────────
    for ncf in nc_files:
        try:
            ds = xr.open_dataset(str(ncf), engine="netcdf4")
            for v in ds.data_vars:
                arr = ds[v].values
                if hasattr(arr, "size") and arr.size > 0:
                    vmin = float(np.nanmin(arr))
                    vmax = float(np.nanmax(arr))
                    _check_palm_var_bounds(v, vmin, vmax, ncf.name, failures, warnings)
            ds.close()
        except Exception:
            pass

    return {
        "passed": len(failures) == 0,
        "hard_failures": failures,
        "soft_warnings": warnings,
        "auto_fixes": fixes,
        "claude_questions": questions,
    }


def _check_palm_var_bounds(
    var: str, vmin: float, vmax: float,
    fname: str, failures: list, warnings: list,
):
    """检查 PALM 变量的物理合理范围。"""
    bounds = {
        "theta":    (200, 350),   # 位温 (K)
        "u":        (-100, 100),  # 纬向风速 (m/s)
        "v":        (-100, 100),  # 经向风速 (m/s)
        "w":        (-50, 50),    # 垂直速度 (m/s)
        "u2":       (0, 10000),   # u'² (m²/s²)
        "v2":       (0, 10000),   # v'²
        "w2":       (0, 10000),   # w'²
        "uv":       (-5000, 5000), # 雷诺应力
        "uw":       (-5000, 5000),
        "vw":       (-5000, 5000),
        "e":        (0, 100),     # TKE (m²/s²)
        "l":        (0, 10000),   # 混合长度 (m)
        "km":       (0, 1000),    # 动量扩散系数
        "kh":       (0, 1000),    # 热量扩散系数
        "prho":     (0, 100),     # 气压扰动
    }
    lo, hi = bounds.get(var.lower(), (None, None))
    if lo is None:
        return

    if vmin < lo or vmax > hi:
        msg = f"{var}=[{vmin:.2f}, {vmax:.2f}] (expect {lo}~{hi})"
        if vmax > hi * 2 or vmin < lo * 0.5:
            failures.append({
                "type": "non_physical_palm_var",
                "severity": "high",
                "file": fname, "variable": var,
                "detail": msg,
            })
        else:
            warnings.append({
                "type": "palm_var_range_suspicious",
                "file": fname, "variable": var,
                "detail": msg,
            })
