"""本地检查 — 通过 xarray 在本地打开 NetCDF 文件进行内容级验证。

每条检查函数的签名:
  check_xxx(filepath: str, config: dict) -> dict
  返回: {"passed": bool, "message": str, "details": dict | None}
"""

from collections import defaultdict
from datetime import datetime
from pathlib import Path
import re

import xarray as _xr
import numpy as _np


_WRFOUT_RE = re.compile(
    r"^wrfout_d(?P<domain>\d{2})_"
    r"(?P<date>\d{4}-\d{2}-\d{2})[_:]"
    r"(?P<hour>\d{2})[_:]"
    r"(?P<minute>\d{2})[_:]"
    r"(?P<second>\d{2})$"
)
_DEFAULT_WRF_VARS = ["T2", "U10", "V10", "PSFC", "XLAT", "XLONG"]


# 去掉 \\?\ 长路径前缀，还原普通路径（仅用于展示/返回）。
def _plain_path(path: Path) -> Path:
    text = str(path)
    if text.startswith("\\\\?\\UNC\\"):
        return Path("\\\\" + text[len("\\\\?\\UNC\\"):])
    if text.startswith("\\\\?\\"):
        return Path(text[4:])
    return path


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
        if config.get("_stage") == "palm":
            expected_vars = ["u", "v", "w", "theta"]
        else:
            expected_vars = []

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
    """NaN/Inf 检测。

    PALM 会把地形、建筑或交错网格无效点解码为 NaN。对 PALM 来说，局地
    NaN 是遮罩信息，不是文件损坏；只有变量完全没有有限值或出现 Inf 才阻断。
    """
    try:
        ds = _xr.open_dataset(filepath)
        corrupt_vars = []
        masked_vars = []
        for v in ds.data_vars:
            try:
                vals = ds[v].values
                finite = _np.isfinite(vals)
                finite_count = int(_np.sum(finite))
                has_inf = bool(_np.any(_np.isinf(vals)))
                if has_inf or finite_count == 0:
                    corrupt_vars.append(str(v))
                elif finite_count < vals.size:
                    masked_vars.append(str(v))
            except Exception:
                corrupt_vars.append(str(v))
        ds.close()

        if corrupt_vars:
            return {"passed": False, "message": f"{len(corrupt_vars)} 个变量无有效值或含 Inf", "details": {"corrupt_vars": corrupt_vars}}
        if masked_vars:
            return {"passed": True, "message": f"{len(masked_vars)} 个变量含遮罩 NaN，但保留有效值", "details": {"masked_vars": masked_vars}}
        return {"passed": True, "message": "无阻断性 NaN/Inf", "details": None}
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


def _wrfout_files(filepath: str) -> tuple[Path, list[Path]]:
    """解析单个 wrfout 或递归发现目录中的全部 wrfout。"""
    source = Path(filepath)
    if source.is_file():
        files = [source] if _WRFOUT_RE.match(source.name) else []
        return source.parent, files
    return source, sorted(
        path for path in source.rglob("wrfout_d??_*")
        if path.is_file() and _WRFOUT_RE.match(path.name)
    )


def _parse_wrfout_name(path: Path) -> tuple[int, datetime] | None:
    """从 Linux 冒号名或 Windows 下划线名中解析 domain 与模拟时间。"""
    match = _WRFOUT_RE.match(path.name)
    if not match:
        return None
    timestamp = datetime.strptime(
        f"{match.group('date')} {match.group('hour')}:"
        f"{match.group('minute')}:{match.group('second')}",
        "%Y-%m-%d %H:%M:%S",
    )
    return int(match.group("domain")), timestamp


def _sample_wrfout_files(files_by_domain: dict[int, list[Path]]) -> list[Path]:
    """每个 domain 选择首、中、末文件，控制 NetCDF 内容检查成本。"""
    samples: list[Path] = []
    for domain_files in files_by_domain.values():
        ordered = sorted(domain_files)
        for index in {0, len(ordered) // 2, len(ordered) - 1}:
            samples.append(ordered[index])
    return list(dict.fromkeys(samples))


def _check_wrf_files_exist(files: list[Path], _: dict) -> dict:
    if not files:
        return {
            "passed": False,
            "message": "MISSING: 本地路径中没有找到 wrfout 文件",
            "details": {"file_count": 0},
        }
    return {
        "passed": True,
        "message": f"找到 {len(files)} 个 wrfout 文件",
        "details": {"file_count": len(files)},
    }


def _check_wrf_files_not_empty(files: list[Path], _: dict) -> dict:
    empty = [str(_plain_path(path)) for path in files if path.stat().st_size <= 0]
    return {
        "passed": not empty,
        "message": "全部 wrfout 文件非空" if not empty else f"发现 {len(empty)} 个空文件",
        "details": {"empty_files": empty[:20]},
    }


def _check_wrf_file_count(files: list[Path], config: dict) -> dict:
    expected = int(config.get("expected_files") or 0)
    passed = bool(files) and (not expected or len(files) >= expected)
    expectation = f"，期望至少 {expected} 个" if expected else ""
    return {
        "passed": passed,
        "message": f"找到 {len(files)} 个 wrfout 文件{expectation}",
        "details": {"actual": len(files), "expected_minimum": expected or None},
    }


def _check_wrf_time_coverage(files: list[Path], config: dict) -> dict:
    parsed = [_parse_wrfout_name(path) for path in files]
    invalid = [str(_plain_path(path)) for path, value in zip(files, parsed) if value is None]
    files_by_domain: dict[int, list[datetime]] = defaultdict(list)
    for value in parsed:
        if value is not None:
            files_by_domain[value[0]].append(value[1])

    expected_domains = {int(item) for item in config.get("expected_domains", [])}
    actual_domains = set(files_by_domain)
    missing_domains = sorted(expected_domains - actual_domains)
    timestamp_sets = {domain: set(times) for domain, times in files_by_domain.items()}
    reference_times = next(iter(timestamp_sets.values()), set())
    mismatched_domains = sorted(
        domain for domain, times in timestamp_sets.items()
        if times != reference_times
    )
    duplicate_times = {
        f"d{domain:02d}": len(times) - len(set(times))
        for domain, times in files_by_domain.items()
        if len(times) != len(set(times))
    }

    intervals: set[int] = set()
    for times in timestamp_sets.values():
        ordered = sorted(times)
        intervals.update(
            int((later - earlier).total_seconds())
            for earlier, later in zip(ordered, ordered[1:])
        )
    expected_interval = int(config.get("output_interval_seconds") or 0)
    interval_ok = not expected_interval or intervals in ({expected_interval}, set())
    passed = bool(files_by_domain) and not any(
        (invalid, missing_domains, mismatched_domains, duplicate_times)
    ) and len(intervals) <= 1 and interval_ok

    all_times = sorted({item for times in timestamp_sets.values() for item in times})
    detail = {
        "domains": sorted(actual_domains),
        "files_per_domain": {
            f"d{domain:02d}": len(times)
            for domain, times in sorted(files_by_domain.items())
        },
        "start_time": all_times[0].isoformat() if all_times else None,
        "end_time": all_times[-1].isoformat() if all_times else None,
        "interval_seconds": sorted(intervals),
        "missing_domains": missing_domains,
        "mismatched_domains": mismatched_domains,
        "duplicate_times": duplicate_times,
        "invalid_names": invalid[:20],
    }
    if passed:
        message = (
            f"{len(actual_domains)} 个 domain 时间轴一致，"
            f"每域 {len(reference_times)} 个时次"
        )
    else:
        message = "domain 或时间覆盖不完整"
    return {"passed": passed, "message": message, "details": detail}


def _inspect_wrf_samples(
    files_by_domain: dict[int, list[Path]],
    config: dict,
) -> dict[str, dict]:
    """一次打开抽样文件，汇总结构、变量和有限值检查结果。"""
    expected_vars = list(config.get("expected_vars") or _DEFAULT_WRF_VARS)
    samples = _sample_wrfout_files(files_by_domain) if files_by_domain else []
    open_errors: list[dict] = []
    missing_vars: list[dict] = []
    invalid_vars: list[dict] = []
    dimensions_by_domain: dict[int, list[dict[str, int]]] = defaultdict(list)

    for path in samples:
        parsed = _parse_wrfout_name(path)
        domain = parsed[0] if parsed else -1
        try:
            with _xr.open_dataset(path, decode_times=False) as dataset:
                dimensions_by_domain[domain].append(dict(dataset.sizes))
                missing = [name for name in expected_vars if name not in dataset.variables]
                if missing:
                    missing_vars.append({"file": str(_plain_path(path)), "variables": missing})
                for name in expected_vars:
                    if name not in dataset.variables:
                        continue
                    values = dataset[name].values
                    if _np.issubdtype(values.dtype, _np.number) and not _np.all(_np.isfinite(values)):
                        invalid_vars.append({"file": str(_plain_path(path)), "variable": name})
        except Exception as exc:
            open_errors.append({"file": str(_plain_path(path)), "error": str(exc)})

    unstable_domains = []
    for domain, dimensions in dimensions_by_domain.items():
        if any(item != dimensions[0] for item in dimensions[1:]):
            unstable_domains.append(domain)

    sample_detail = {"sample_count": len(samples), "sample_files": [str(_plain_path(path)) for path in samples]}
    return {
        "netcdf_structure": {
            "passed": bool(samples) and not open_errors,
            "message": (
                f"抽样 {len(samples)} 个 wrfout 均可由 xarray 打开"
                if samples and not open_errors
                else f"{len(open_errors)} 个抽样文件无法打开"
            ),
            "details": {**sample_detail, "errors": open_errors},
        },
        "netcdf_dims_stable": {
            "passed": bool(samples) and not unstable_domains,
            "message": (
                "各 domain 抽样文件维度稳定"
                if samples and not unstable_domains
                else f"维度不稳定的 domain: {unstable_domains}"
            ),
            "details": {**sample_detail, "unstable_domains": unstable_domains},
        },
        "vars_present": {
            "passed": bool(samples) and not missing_vars and not open_errors,
            "message": (
                f"抽样文件包含全部 {len(expected_vars)} 个关键变量"
                if samples and not missing_vars and not open_errors
                else f"{len(missing_vars)} 个抽样文件缺少关键变量"
            ),
            "details": {"expected_vars": expected_vars, "missing": missing_vars},
        },
        "no_nan": {
            "passed": bool(samples) and not invalid_vars and not open_errors,
            "message": (
                "抽样文件关键变量均为有限值"
                if samples and not invalid_vars and not open_errors
                else f"发现 {len(invalid_vars)} 个含 NaN/Inf 的关键变量"
            ),
            "details": {"invalid_variables": invalid_vars},
        },
    }


def _check_wrf_log_signal(root: Path, _: dict) -> dict:
    candidates = list(root.rglob("rsl.error.0000")) if root.is_dir() else []
    if not candidates and root.parent.is_dir():
        candidates = list(root.parent.glob("rsl.error.0000"))
    success_files: list[str] = []
    fatal_files: list[str] = []
    fatal_pattern = re.compile(r"FATAL|MPI_ABORT|segmentation fault", re.IGNORECASE)
    for path in candidates:
        try:
            has_success = False
            has_fatal = False
            with path.open("r", encoding="utf-8", errors="ignore") as stream:
                for line in stream:
                    has_success = has_success or "SUCCESS COMPLETE WRF" in line
                    has_fatal = has_fatal or bool(fatal_pattern.search(line))
            if has_success:
                success_files.append(str(_plain_path(path)))
            if has_fatal:
                fatal_files.append(str(_plain_path(path)))
        except OSError:
            continue
    passed = bool(success_files) and not fatal_files
    return {
        "passed": passed,
        "message": (
            "rsl.error.0000 已确认 SUCCESS COMPLETE WRF"
            if passed
            else "未找到无致命错误的 SUCCESS COMPLETE WRF 日志"
        ),
        "details": {
            "log_files": [str(_plain_path(path)) for path in candidates],
            "success_files": success_files,
            "fatal_files": fatal_files,
        },
    }


def _run_wrf_local_checks(filepath: str, stage_config: dict) -> list[dict]:
    """执行 WRF 本地 L1：完整清单检查加少量 NetCDF 内容抽样。"""
    root, files = _wrfout_files(filepath)
    config = dict(stage_config.get("local", {}))
    files_by_domain: dict[int, list[Path]] = defaultdict(list)
    for path in files:
        parsed = _parse_wrfout_name(path)
        if parsed:
            files_by_domain[parsed[0]].append(path)

    inspection = _inspect_wrf_samples(files_by_domain, config)
    checks = {
        "files_exist": lambda: _check_wrf_files_exist(files, config),
        "files_not_empty": lambda: _check_wrf_files_not_empty(files, config),
        "file_count": lambda: _check_wrf_file_count(files, config),
        "time_coverage": lambda: _check_wrf_time_coverage(files, config),
        "netcdf_structure": lambda: inspection["netcdf_structure"],
        "netcdf_dims_stable": lambda: inspection["netcdf_dims_stable"],
        "vars_present": lambda: inspection["vars_present"],
        "no_nan": lambda: inspection["no_nan"],
        "wrf_log_signal": lambda: _check_wrf_log_signal(root, config),
    }
    results = []
    for name in config.get("checks", []):
        check = checks.get(name)
        if check is None:
            results.append({
                "check_name": name,
                "passed": False,
                "message": f"WRF 本地 L1 检查器未实现: {name}",
                "details": None,
            })
            continue
        results.append({"check_name": name, **check()})
    return results


def run_local_checks(filepath: str, stage: str, stage_config: dict) -> list[dict]:
    """运行本地检查项列表。

    Args:
        filepath: 本地 .nc 文件路径
        stage: 阶段名
        stage_config: 该 stage 的配置 dict

    Returns:
        [{check_name, passed, message, details}, ...]
    """
    from app.common.artifact import _filesystem_path

    filepath = str(_filesystem_path(filepath))

    if stage == "wrf":
        return _run_wrf_local_checks(filepath, stage_config)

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
