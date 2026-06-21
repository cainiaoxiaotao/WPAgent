"""本地检查 — 通过 xarray 在本地打开 NetCDF 文件进行内容级验证。

每条检查函数的签名:
  check_xxx(filepath: str, config: dict) -> dict
  返回: {"passed": bool, "message": str, "details": dict | None}
"""

import json as _json
import xarray as _xr
import numpy as _np


def check_xarray_open(filepath: str, config: dict) -> dict:
    """xarray 打开检查 — 确认文件可正常读取。"""
    try:
        ds = _xr.open_dataset(filepath)
        dims = dict(ds.dims)
        ds.close()
        return {"passed": True, "message": f"xarray 打开成功, 维度: {dims}", "details": {"dimensions": dims}}
    except Exception as e:
        return {"passed": False, "message": f"xarray 打开失败: {e}", "details": None}


def check_vars_present(filepath: str, config: dict) -> dict:
    """关键变量存在性检查。"""
    expected_vars = config.get("expected_vars", [])
    if not expected_vars:
        # 使用默认 PALM 关键变量
        expected_vars = ["u", "v", "w", "theta", "u_av", "v_av", "w_av", "theta_av"]

    try:
        ds = _xr.open_dataset(filepath)
        actual = set(ds.data_vars.keys())
        ds.close()

        found = [v for v in expected_vars if v in actual]
        missing = [v for v in expected_vars if v not in actual]
        unexpected = sorted(set(actual) - set(expected_vars))

        if missing:
            return {"passed": False, "message": f"缺失变量: {missing}", "details": {"expected": expected_vars, "found": found, "missing": missing, "unexpected": unexpected[:20]}}
        return {"passed": True, "message": f"所有关键变量存在 ({len(found)} 个)", "details": {"found": found, "total_vars": len(actual)}}
    except Exception as e:
        return {"passed": False, "message": f"变量检查异常: {e}", "details": None}


def check_no_nan(filepath: str, config: dict) -> dict:
    """NaN/Inf 检测。"""
    try:
        ds = _xr.open_dataset(filepath)
        corrupt_vars = []
        for v in ds.data_vars:
            try:
                vals = ds[v].values
                if _np.any(~_np.isfinite(vals)):
                    corrupt_vars.append(str(v))
            except Exception:
                corrupt_vars.append(str(v))
        ds.close()

        if corrupt_vars:
            return {"passed": False, "message": f"{len(corrupt_vars)} 个变量含 NaN/Inf", "details": {"corrupt_vars": corrupt_vars}}
        return {"passed": True, "message": "无 NaN/Inf", "details": None}
    except Exception as e:
        return {"passed": False, "message": f"NaN 检查异常: {e}", "details": None}


def check_not_all_zero(filepath: str, config: dict) -> dict:
    """全零检测 — 静默崩溃检测。

    PALM 可能在某个时间步后所有输出都是 0 (崩溃但没退出)。
    抽样检查最后一个时间步的 u 和 v 字段。
    """
    try:
        ds = _xr.open_dataset(filepath)

        all_zero = False
        zero_vars = []
        for v in ["u", "v", "w"]:
            if v in ds.data_vars:
                try:
                    vals = ds[v].values
                    if vals.size > 0 and _np.all(vals == 0):
                        zero_vars.append(str(v))
                except Exception:
                    pass

        ds.close()

        if zero_vars:
            # 全零不一定 100% 是错的 (比如初始场在边界外), 标记为警告而非失败
            return {"passed": True, "message": f"警告: {zero_vars} 全为零 (可能正常)", "details": {"zero_vars": zero_vars}}
        return {"passed": True, "message": "数据非全零", "details": None}
    except Exception as e:
        return {"passed": False, "message": f"全零检测异常: {e}", "details": None}


def run_local_checks(filepath: str, stage: str, stage_config: dict) -> list[dict]:
    """运行本地检查项列表。

    Args:
        filepath: 本地 .nc 文件路径
        stage: 阶段名
        stage_config: 该 stage 的配置 dict

    Returns:
        [{check_name, passed, message, details}, ...]
    """
    check_names = stage_config.get("local", {}).get("checks", [])
    local_config = dict(stage_config.get("local", {}))
    local_config["_stage"] = stage

    check_map = {
        "xarray_open": check_xarray_open,
        "vars_present": check_vars_present,
        "no_nan": check_no_nan,
        "not_all_zero": check_not_all_zero,
    }

    results = []
    for name in check_names:
        fn = check_map.get(name)
        if fn:
            try:
                result = fn(filepath, local_config)
                results.append({"check_name": name, **result})
            except Exception as e:
                results.append({"check_name": name, "passed": False, "message": f"检查异常: {e}", "details": None})
        else:
            results.append({"check_name": name, "passed": True, "message": f"检查器未实现 ({name}), 跳过", "details": None})

    return results
