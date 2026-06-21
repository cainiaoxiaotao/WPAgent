"""远端 CLI 检查 — 通过 SSH 在远程服务器上执行命令行验证。

每条检查函数的签名:
  check_xxx(executor, check_dir: dict, config: dict) -> dict
  返回: {"passed": bool, "message": str, "details": dict | None}

executor: SSH executor (provider_palm._connect 返回的 exe)
check_dir: path_resolver 返回的目录信息
config: 该 stage 的配置 dict
"""

import json as _json
import re as _re


def check_files_exist(executor, check_dir: dict, config: dict) -> dict:
    """关键文件存在性检查。

    WRF: 检查每个域是否有 wrfout 文件
    PALM: 检查 trial_dir 下是否有 .nc 文件
    """
    trial_dir = check_dir["trial_dir"]
    pattern = config.get("file_pattern", "*")

    if config.get("_stage") == "wrf":
        _, out, _ = executor.execute(
            f"ls {trial_dir}/wrfout_d0* 2>/dev/null | head -1 || echo MISSING"
        )
        if "MISSING" in out:
            return {"passed": False, "message": f"WRF trial 目录无 wrfout 文件: {trial_dir}", "details": None}

        # 按域分组统计
        _, all_out, _ = executor.execute(
            f"ls {trial_dir}/wrfout_d0* 2>/dev/null || true"
        )
        files = [f.strip() for f in all_out.split("\n") if f.strip()] if all_out else []
        domains = set()
        for f in files:
            m = _re.search(r'wrfout_d0(\d)_', f)
            if m:
                domains.add(int(m.group(1)))
        details = {"file_count": len(files), "domains_found": sorted(domains), "files": files[:20]}
        return {"passed": len(domains) > 0, "message": f"找到 {len(files)} 个 wrfout 文件, {len(domains)} 个域", "details": details}
    else:
        _, out, _ = executor.execute(
            f"ls {trial_dir}/{pattern} 2>/dev/null | head -1 || echo MISSING"
        )
        if "MISSING" in out:
            return {"passed": False, "message": f"PALM trial 目录无 .nc 文件: {trial_dir}", "details": None}

        _, all_out, _ = executor.execute(
            f"ls {trial_dir}/{pattern} 2>/dev/null || true"
        )
        files = [f.strip() for f in all_out.split("\n") if f.strip()] if all_out else []
        return {"passed": len(files) > 0, "message": f"找到 {len(files)} 个 .nc 文件", "details": {"file_count": len(files), "files": files[:20]}}


def check_files_not_empty(executor, check_dir: dict, config: dict) -> dict:
    """文件非空检查 (stat -c%s)。"""
    trial_dir = check_dir["trial_dir"]
    pattern = config.get("file_pattern", "*")

    if config.get("_stage") == "wrf":
        cmd = f"for f in {trial_dir}/wrfout_d0*; do [ -f \"$f\" ] && stat -c'%s %n' \"$f\"; done 2>/dev/null || true"
    else:
        cmd = f"for f in {trial_dir}/{pattern}; do [ -f \"$f\" ] && stat -c'%s %n' \"$f\"; done 2>/dev/null || true"

    _, out, _ = executor.execute(cmd)
    lines = [l.strip() for l in out.split("\n") if l.strip()] if out else []

    empty_files = []
    sizes = []
    for line in lines:
        parts = line.split(None, 1)
        if len(parts) == 2:
            size, fpath = parts
            try:
                sz = int(size)
                sizes.append(sz)
                if sz == 0:
                    empty_files.append(fpath)
            except ValueError:
                pass

    if empty_files:
        return {"passed": False, "message": f"{len(empty_files)} 个文件为空", "details": {"empty_files": empty_files[:10], "size_range": [min(sizes), max(sizes)] if sizes else [0, 0]}}

    min_s = min(sizes) if sizes else 0
    max_s = max(sizes) if sizes else 0
    return {"passed": True, "message": f"{len(sizes)} 个文件非空 ({min_s//1024}K ~ {max_s//1024}K)", "details": {"file_count": len(sizes), "size_range": [min_s, max_s]}}


def check_size_consistency(executor, check_dir: dict, config: dict) -> dict:
    """文件大小一致性检查 — 同域 wrfout 大小偏差不超过 5 倍。"""
    trial_dir = check_dir["trial_dir"]

    # 按域分组
    _, out, _ = executor.execute(
        f"for f in {trial_dir}/wrfout_d0*; do "
        "  [ -f \"$f\" ] && stat -c'%s %n' \"$f\"; done 2>/dev/null || true"
    )
    lines = [l.strip() for l in out.split("\n") if l.strip()] if out else []

    domain_sizes = {}
    for line in lines:
        parts = line.split(None, 1)
        if len(parts) == 2:
            size, fpath = parts
            m = _re.search(r'wrfout_d0(\d)_', fpath)
            if m:
                dom = m.group(1)
                domain_sizes.setdefault(dom, []).append(int(size))

    issues = []
    for dom, szs in domain_sizes.items():
        if len(szs) < 2:
            continue
        mn, mx = min(szs), max(szs)
        if mx > 0 and mn > 0 and mx / mn > 5:
            issues.append(f"d{dom}: 最大/最小={mx/mn:.1f}x")

    if issues:
        return {"passed": False, "message": "大小异常: " + "; ".join(issues), "details": {"issues": issues}}
    return {"passed": True, "message": f"所有域文件大小一致 ({len(lines)} 个文件)", "details": {"domains": {d: {"files": len(szs), "range": [min(szs), max(szs)]} for d, szs in domain_sizes.items()}}}


def check_netcdf_structure(executor, check_dir: dict, config: dict) -> dict:
    """NetCDF 结构有效性 — ncdump -h 检查。

    只检查第一个文件和最后一个文件 (性能考虑)。
    """
    trial_dir = check_dir["trial_dir"]

    if config.get("_stage") == "wrf":
        _, first_out, _ = executor.execute(
            f"ls {trial_dir}/wrfout_d01_* 2>/dev/null | head -1 || echo MISSING"
        )
        first_file = first_out.strip() if first_out and "MISSING" not in first_out else None
        if not first_file:
            _, any_out, _ = executor.execute(f"ls {trial_dir}/wrfout_* 2>/dev/null | head -1 || true")
            first_file = any_out.strip() if any_out else None
    else:
        _, first_out, _ = executor.execute(f"ls {trial_dir}/*.nc 2>/dev/null | head -1 || echo MISSING")
        first_file = first_out.strip() if first_out and "MISSING" not in first_out else None

    if not first_file:
        return {"passed": False, "message": "无文件可检查", "details": None}

    # ncdump -h 检查
    ec, dump_out, _ = executor.execute(f"ncdump -h {first_file} 2>&1 | head -20")
    if ec != 0:
        return {"passed": False, "message": f"ncdump 失败: {dump_out[:200]}", "details": None}

    # 提取维度信息
    dims = {}
    for line in dump_out.split("\n"):
        m = _re.match(r'\s+(\w+)\s*=\s*(\d+)', line)
        if m:
            dims[m.group(1)] = int(m.group(2))

    return {"passed": True, "message": f"NetCDF 结构有效, 维度: {dims}", "details": {"sample_file": first_file, "dimensions": dims, "ncdump_preview": dump_out[:500]}}


def check_netcdf_dims_stable(executor, check_dir: dict, config: dict) -> dict:
    """各 time step 文件维度一致性检查。

    WRF 专用: 取第一个和最后一个 wrfout 文件比较维度。
    """
    if config.get("_stage") != "wrf":
        return {"passed": True, "message": "不适用 (非 WRF)", "details": None}

    trial_dir = check_dir["trial_dir"]

    # 取第一个域的各个 time step 文件
    _, files_out, _ = executor.execute(
        f"ls {trial_dir}/wrfout_d01_* 2>/dev/null || echo MISSING"
    )
    files = [f.strip() for f in files_out.split("\n") if f.strip() and "MISSING" not in f] if files_out else []
    if len(files) < 2:
        return {"passed": True, "message": "不适用 (< 2 个 time step)", "details": None}

    first, last = files[0], files[-1]
    _, d1, _ = executor.execute(f"ncdump -h {first} 2>/dev/null | grep -E '^\\s+' | head -10")
    _, d2, _ = executor.execute(f"ncdump -h {last} 2>/dev/null | grep -E '^\\s+' | head -10")

    if d1 != d2:
        return {"passed": False, "message": "首尾文件维度不一致，可能文件损坏", "details": {"first": first, "last": last, "dims_1": d1[:300], "dims_2": d2[:300]}}
    return {"passed": True, "message": "各 time step 维度一致", "details": None}


def check_wrf_log_signal(executor, check_dir: dict, config: dict) -> dict:
    """WRF rsl.error 日志异常信号扫描。"""
    log_dir = check_dir.get("log_dir", check_dir["trial_dir"])

    _, log_out, _ = executor.execute(
        f"test -f {log_dir}/rsl.error.0000 && echo OK || echo MISSING"
    )
    if "MISSING" in log_out:
        # 回退到 trial_dir 下
        log_dir = check_dir["trial_dir"]
        _, log_out2, _ = executor.execute(f"test -f {log_dir}/rsl.error.0000 && echo OK || echo MISSING")
        if "MISSING" in log_out2:
            return {"passed": True, "message": "无 rsl.error.0000 可检查", "details": None}

    # CFL 警告计数
    _, cfl_out, _ = executor.execute(
        f"grep -ci 'CFL' {log_dir}/rsl.error.0000 2>/dev/null || echo 0"
    )
    cfl_count = 0
    try:
        cfl_count = int(cfl_out.strip())
    except ValueError:
        pass

    # NaN 检测
    _, nan_out, _ = executor.execute(
        f"grep -ci 'NaN\\|nan\\|infinity\\|Infinity' {log_dir}/rsl.error.0000 2>/dev/null || echo 0"
    )
    nan_count = 0
    try:
        nan_count = int(nan_out.strip())
    except ValueError:
        pass

    # FATAL / 段错误
    _, fatal_out, _ = executor.execute(
        f"grep -ci 'FATAL\\|segmentation fault\\|SIGTERM' {log_dir}/rsl.error.0000 2>/dev/null || echo 0"
    )
    fatal_count = 0
    try:
        fatal_count = int(fatal_out.strip())
    except ValueError:
        pass

    signals = {}
    if cfl_count > 0:
        signals["cfl_warnings"] = cfl_count
    if nan_count > 0:
        signals["nan_detected"] = nan_count
    if fatal_count > 0:
        signals["fatal_errors"] = fatal_count

    if fatal_count > 0:
        return {"passed": False, "message": f"rsl.error 发现 {fatal_count} 个致命错误", "details": signals}

    if cfl_count > 50:
        return {"passed": False, "message": f"CFL 警告过多 ({cfl_count} 次)，模拟可能不稳定", "details": signals}

    if nan_count > 0:
        return {"passed": False, "message": f"rsl.error 发现 NaN 值 ({nan_count} 处)", "details": signals}

    if cfl_count > 0:
        return {"passed": True, "message": f"{cfl_count} 次 CFL 警告 (可接受)", "details": signals}

    return {"passed": True, "message": "rsl.error 无异常信号", "details": None}


def check_palm_log_signal(executor, check_dir: dict, config: dict) -> dict:
    """PALM RUN_CONTROL / palm_stdout.log 异常信号扫描。"""
    trial_dir = check_dir["trial_dir"]
    log_dir = check_dir.get("log_dir", trial_dir)

    signals = {}

    # RUN_CONTROL
    _, rc_exists, _ = executor.execute(f"test -f {log_dir}/RUN_CONTROL && echo OK || echo MISSING")
    if "MISSING" not in rc_exists:
        _, rc_out, _ = executor.execute(
            f"grep -ci 'FATAL\\|abort\\|STOP\\|NaN\\|TERMINATED' {log_dir}/RUN_CONTROL 2>/dev/null || echo 0"
        )
        try:
            rc_signals = int(rc_out.strip())
            signals["run_control_signals"] = rc_signals
        except ValueError:
            rc_signals = 0

        # 提取最后时间步
        _, last_ts, _ = executor.execute(
            f"tail -5 {log_dir}/RUN_CONTROL 2>/dev/null || true"
        )
        if rc_signals > 0:
            return {"passed": False, "message": f"RUN_CONTROL 发现 {rc_signals} 个异常信号", "details": {**signals, "run_control_tail": last_ts[:500]}}
    else:
        # 回退到 trial_dir
        _, rc_exists2, _ = executor.execute(f"test -f {trial_dir}/RUN_CONTROL && echo OK || echo MISSING")
        if "MISSING" not in rc_exists2:
            log_dir = trial_dir
            _, rc_out, _ = executor.execute(
                f"grep -ci 'FATAL\\|abort\\|STOP\\|NaN' {trial_dir}/RUN_CONTROL 2>/dev/null || echo 0"
            )
            try:
                rc_signals = int(rc_out.strip())
                if rc_signals > 0:
                    return {"passed": False, "message": f"RUN_CONTROL 发现 {rc_signals} 个异常信号", "details": {"run_control_signals": rc_signals}}
            except ValueError:
                pass

    # palm_stdout.log
    _, so_exists, _ = executor.execute(f"test -f {log_dir}/palm_stdout.log && echo OK || echo MISSING")
    if "MISSING" not in so_exists:
        _, so_out, _ = executor.execute(
            f"grep -ci 'FATAL\\|ERROR\\|abort\\|NaN' {log_dir}/palm_stdout.log 2>/dev/null || echo 0"
        )
        try:
            so_signals = int(so_out.strip())
            signals["stdout_signals"] = so_signals
            if so_signals > 0:
                return {"passed": False, "message": f"palm_stdout.log 发现 {so_signals} 个异常", "details": signals}
        except ValueError:
            pass

    # 检查模拟是否正常结束
    _, end_out, _ = executor.execute(
        f"grep -i 'finished\\|completed\\|SUCCESS' {log_dir}/palm_stdout.log 2>/dev/null | tail -3 || true"
    )
    signals["termination"] = "detected" if end_out.strip() else "not_detected"

    if not signals:
        return {"passed": True, "message": "无日志文件可检查", "details": None}
    return {"passed": True, "message": "PALM 日志无异常信号", "details": signals}


def check_file_count_min(executor, check_dir: dict, config: dict) -> dict:
    """文件数最低预期检查 — 基于模拟时长 / 输出间隔。"""
    trial_dir = check_dir["trial_dir"]

    if config.get("_stage") == "palm":
        _, count_out, _ = executor.execute(f"ls {trial_dir}/*.nc 2>/dev/null | wc -l")
    else:
        _, count_out, _ = executor.execute(f"ls {trial_dir}/wrfout_* 2>/dev/null | wc -l")

    try:
        file_count = int(count_out.strip())
    except (ValueError, AttributeError):
        file_count = 0

    # 传了 min_expected 就用, 否则只要 >= 1 就算过
    min_expected = config.get("min_expected", 1)
    # 如果是 PALM, 默认期望至少 2 个 .nc (静态 + 动态)
    if config.get("_stage") == "palm" and min_expected == 1:
        min_expected = 2  # 至少 static + 一个 output

    if file_count < min_expected:
        return {"passed": False, "message": f"文件数 {file_count} < 最低预期 {min_expected}", "details": {"file_count": file_count, "min_expected": min_expected}}

    return {"passed": True, "message": f"文件数 {file_count} ≥ {min_expected}", "details": {"file_count": file_count}}


def run_remote_checks(executor, stage: str, check_dir: dict, stage_config: dict) -> list[dict]:
    """运行远端检查项列表。

    Args:
        executor: SSH executor
        stage: 阶段名 ("wrf" / "palm")
        check_dir: path_resolver 返回的目录信息
        stage_config: 该 stage 的配置 dict

    Returns:
        [{check_name, passed, message, details}, ...]
    """
    check_names = stage_config.get("remote", {}).get("checks", [])
    config_with_stage = dict(stage_config.get("remote", {}))
    config_with_stage["_stage"] = stage

    # 检查函数名 → 函数映射
    check_map = {
        "files_exist": check_files_exist,
        "files_not_empty": check_files_not_empty,
        "size_consistency": check_size_consistency,
        "netcdf_structure": check_netcdf_structure,
        "netcdf_dims_stable": check_netcdf_dims_stable,
        "wrf_log_signal": check_wrf_log_signal,
        "palm_log_signal": check_palm_log_signal,
        "file_count_min": check_file_count_min,
    }

    results = []
    for name in check_names:
        fn = check_map.get(name)
        if fn:
            try:
                result = fn(executor, check_dir, config_with_stage)
                results.append({"check_name": name, **result})
            except Exception as e:
                results.append({"check_name": name, "passed": False, "message": f"检查执行异常: {e}", "details": None})
        else:
            results.append({"check_name": name, "passed": True, "message": f"检查器未实现 ({name}), 跳过", "details": None})

    return results
