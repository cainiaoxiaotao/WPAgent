"""工具输出摘要器 — 为 LLM 自动提取关键信息，减少解析大 JSON 的负担。

每个工具返回原始 JSON 给 LLM 后，LLM 需要自己从中找关键信息。这个模块
自动提取摘要，以 _llm_summary 字段注入结果中，LLM 读摘要就能了解全局。

用法：
    from app.functions.tool_output_summarizer import summarize_tool_result
    summary = summarize_tool_result("extract_metrics", raw_result_dict)
    # → "d01: T2=285-302K, WSPD=0-12m/s | d02: T2=286-301K, WSPD=0-15m/s"
"""

from __future__ import annotations


def summarize_tool_result(tool_name: str, result: dict) -> str | None:
    """为工具执行结果生成 LLM 可读的短摘要。

    Args:
        tool_name: 工具名
        result: 工具返回的 dict（已解析为 Python 对象）

    Returns:
        摘要字符串（≤500 字符），或 None（无适合的摘要格式）
    """
    summarizer = _SUMMARIZERS.get(tool_name)
    if summarizer is None:
        # 尝试用前缀匹配
        for prefix, fn in _SUMMARIZERS.items():
            if tool_name.startswith(prefix):
                summarizer = fn
                break
    if summarizer is None:
        return None
    try:
        return summarizer(result)
    except Exception:
        return None


def _summarize_remote_env(result: dict) -> str:
    """check_remote_env 摘要"""
    items = result.get("check_items") or result
    parts = []

    era5 = items.get("era5_data", {})
    files = era5.get("total_files", 0)
    if files:
        iv = era5.get("detected_interval_seconds", 0)
        nl = era5.get("num_metgrid_levels", "")
        detail = f"ERA5:{files}files"
        if iv:
            detail += f" {iv//3600}h"
        if nl and nl != "N/A":
            nl_v = str(nl).split()[0]
            detail += f" {nl_v}lev"
        parts.append(detail)

    vtable = items.get("vtable", {})
    v_cur = str(vtable.get("current", ""))
    parts.append(f"VTable={'OK' if 'Vtable' in v_cur else 'MISS'}")

    wps = items.get("wps_executables", {})
    wps_ok = sum(1 for v in wps.values() if v == "OK")
    if wps:
        parts.append(f"WPS:{wps_ok}/{len(wps)}")

    wrf_dir = items.get("wrf_run_dir", {})
    wrf_ok = sum(1 for v in wrf_dir.values() if "MISSING" not in str(v))
    if wrf_dir:
        parts.append(f"WRF:{wrf_ok}/{len(wrf_dir)}")

    disk = items.get("disk_space", "")
    if not disk:
        disk = items.get("disk", "")
    if disk:
        disk_parts = str(disk).split()
        if len(disk_parts) >= 4:
            parts.append(f"disk:{disk_parts[3]}free")
        else:
            parts.append(f"disk:{disk}")

    return " | ".join(parts)


def _summarize_extract_metrics(result: dict) -> str:
    """extract_metrics 摘要 — 每个域的 T2 和风速范围"""
    domains = result.get("domains", {})
    if not domains:
        return "no domains"
    parts = []
    for dkey in sorted(domains.keys()):
        dval = domains[dkey]
        dims = dval.get("dimensions", {})
        surface = dval.get("surface", {})

        t2 = surface.get("T2", {})
        wspd = surface.get("WSPD10", {}) or surface.get("wind_speed", {})

        dparts = [dkey]
        if dims:
            dparts.append(f"{dims.get('west_east','?')}x{dims.get('south_north','?')}")

        t2_str = ""
        if t2:
            tmin = t2.get("min", "")
            tmax = t2.get("max", "")
            tmean = t2.get("mean", "")
            t2_str = f"T2={tmin}-{tmax}"
            if tmean:
                t2_str += f"({tmean})"

        wspd_str = ""
        if wspd:
            wmin = wspd.get("min", "")
            wmax = wspd.get("max", "")
            wspd_str = f"WSPD={wmin}-{wmax}"

        val = ",".join(filter(None, [t2_str, wspd_str]))
        if val:
            dparts.append(val)

        if t2:
            t2_mean = t2.get("mean", 0)
            if isinstance(t2_mean, (int, float)):
                if t2_mean < 250 or t2_mean > 320:
                    dparts.append("⚠T2异常")
        if wspd:
            wmax = wspd.get("max", 0)
            if isinstance(wmax, (int, float)) and wmax > 50:
                dparts.append("⚠风速异常")

        parts.append(" ".join(dparts))

    return " | ".join(parts)


def _summarize_guard_check(result: dict) -> str:
    """check_guard 摘要"""
    passed = result.get("passed", True)
    hard = result.get("hard_failures", [])
    soft = result.get("soft_warnings", [])
    fixes = result.get("auto_fixes", [])

    parts = ["PASS" if passed else "FAIL"]
    if hard:
        parts.append(f"hard:{len(hard)}")
    if soft:
        parts.append(f"warn:{len(soft)}")
    if fixes:
        parts.append(f"fix:{len(fixes)}")

    # 具体失败信息
    fail_details = []
    for f in hard:
        msg = f.get("message", f.get("check", ""))[:60]
        if msg:
            fail_details.append(msg)
    if fail_details:
        parts.append("[" + "; ".join(fail_details[:2]) + "]")

    return " ".join(parts)


def _summarize_requirement_check(result: dict) -> str:
    """check_requirement 摘要"""
    passed = result.get("passed", False)
    errors = result.get("errors", [])
    missing = result.get("missing", [])
    unreadable = result.get("unreadable", [])

    parts = ["PASS" if passed else "FAIL"]
    if errors:
        parts.append(f"errors:{len(errors)}")
    if missing:
        parts.append(f"missing:{len(missing)}")
    if unreadable:
        parts.append(f"unreadable:{len(unreadable)}")

    if errors:
        parts.append("[" + errors[0][:60] + "]")

    return " ".join(parts)


def _summarize_inspect_wrfout(result: dict) -> str:
    """inspect_wrfout 摘要"""
    if result.get("status") == "failed":
        return f"FAIL: {result.get('error', 'unknown')}"

    parts = [result.get("file", "?")]
    size = result.get("size_readable", "")
    if size:
        parts.append(size)

    dims = result.get("dimensions", {})
    if dims:
        dim_str = ",".join(f"{k}={v}" for k, v in sorted(dims.items()))
        parts.append(dim_str)

    found = result.get("key_vars_found", [])
    missing = result.get("key_vars_missing", [])
    if found:
        parts.append(f"vars={len(found)}")
    if missing:
        missing_short = [v for v in missing if v in ("T2", "U10", "V10", "PSFC")]
        if missing_short:
            parts.append(f"miss:{','.join(missing_short)}")

    lat = result.get("lat_range", [])
    lon = result.get("lon_range", [])
    if lat and lon:
        parts.append(f"lat{lat[0]:.1f}-{lat[1]:.1f}")
        parts.append(f"lon{lon[0]:.1f}-{lon[1]:.1f}")

    return " ".join(parts)


def _summarize_diagnose_rsl(result: dict) -> str:
    """diagnose_rsl_log 摘要"""
    total = result.get("total_lines", 0)
    cfl = result.get("cfl_count", 0)
    findings = result.get("findings", [])

    parts = [f"{total}lines"]
    if cfl > 0:
        cfl_doms = result.get("cfl_domains")
        dom_str = f"({cfl_doms})" if cfl_doms else ""
        parts.append(f"CFLx{cfl}{dom_str}")

    if findings:
        sigs = [f.get("signature", "?") for f in findings[:3]]
        parts.append("found:" + ",".join(sigs))

    summary = result.get("summary", "")
    if summary and len(summary) < 100:
        parts.append(summary)

    # 如果有建议参数
    suggested = result.get("suggested_params")
    if suggested:
        param_str = ",".join(f"{k}={v}" for k, v in suggested.items())
        parts.append(f"fix:{param_str}")

    return " | ".join(parts)


def _summarize_generate_namelist(result: dict) -> str:
    """generate_namelist 摘要"""
    if result.get("status") == "failed":
        return "FAIL"
    params = result.get("params_used", {})
    dx = params.get("dx", [])
    md = params.get("max_dom", 1)
    parts = [f"{md}dom"]
    if isinstance(dx, list) and dx:
        res = [f"d{i+1}={int(d)//1000}km" if int(d) >= 1000 else f"d{i+1}={int(d)}m"
               for i, d in enumerate(dx[:md])]
        parts.append(" ".join(res))
    phys = params.get("physics", {})
    if phys:
        parts.append(f"mp={phys.get('mp_physics','?')}")
    files = result.get("files", [])
    if files:
        parts.append(f"files:{len(files)}")
    up = result.get("unresolved_placeholders")
    if up:
        parts.append(f"⚠unresolved:{len(up)}")
    return " | ".join(parts)


def _summarize_save_namelist_config(result: dict) -> str:
    """save_namelist_config 摘要。"""
    if result.get("status") == "failed":
        return f"FAIL: {result.get('error', 'unknown')}"
    wps_version = result.get("wps_config_version_id", "?")
    wrf_version = result.get("wrf_config_version_id", "?")
    return f"wps={wps_version} wrf={wrf_version} files=2"


def _summarize_run_wrf(result: dict) -> str:
    """run_wrf 摘要"""
    if result.get("status") == "failed":
        err = result.get("error", "unknown")
        phases = result.get("phases", {})
        failed_phases = [k for k, v in phases.items() if v.get("ec", 0) != 0]
        if failed_phases:
            return f"FAIL@{','.join(failed_phases)}: {err}"
        return f"FAIL: {err}"

    domains = result.get("domains", [])
    wrfout_count = result.get("wrfout_count", 0)
    phases = result.get("phase_status", {})
    def _compact_status(value: object) -> str:
        status = str(value).lower()
        if status in {"succeeded", "completed", "pass", "passed"}:
            return "ok"
        if status in {"failed", "error", "crashed", "rejected"}:
            return "failed"
        return status or "done"

    phase_str = ",".join(f"{k}:{_compact_status(v)}" for k, v in sorted(phases.items()))

    return f"doms={domains} wrfout={wrfout_count} phases=[{phase_str}]"


def _summarize_download_trial(result: dict) -> str:
    """download_trial 摘要"""
    if result.get("status") in ("failed", "error"):
        return f"FAIL: {result.get('error', 'unknown')}"
    dl = result.get("downloaded", 0)
    total = result.get("total_remote", 0)
    trial_dir = result.get("trial_dir", "")
    files = result.get("files", [])
    wrfouts = [f for f in files if "wrfout" in f]
    others = [f for f in files if "wrfout" not in f]
    return f"{dl}/{total}files wrfout={len(wrfouts)} other={len(others)} {trial_dir}"


def _summarize_validate_namelist(result: dict) -> str:
    """validate_namelist_config 摘要"""
    valid = result.get("valid", True)
    errors = result.get("errors", [])
    warnings = result.get("warnings", [])

    if valid and not warnings:
        return "PASS"
    parts = []
    if not valid:
        parts.append(f"FAIL({len(errors)})")
    if warnings:
        parts.append(f"warn({len(warnings)})")

    # 具体错误摘要
    if errors:
        parts.append("[" + errors[0][:80] + "]")

    # 如果有分析建议
    analysis = result.get("_error_analysis", {})
    if analysis:
        fix = analysis.get("fix", "")
        if fix:
            parts.append(f"fix:{fix[:60]}")

    return " ".join(parts)


def _summarize_apply_changes(result: dict) -> str:
    """apply_changes 摘要"""
    if result.get("status") == "rejected":
        return f"REJECTED: {result.get('errors', ['unknown'])[0][:80]}"
    if result.get("status") == "requires_regeneration":
        parameters = result.get("affected_parameters", [])
        return f"REQUIRES_REGENERATION: [{','.join(parameters)}]"
    changes = result.get("changes", [])
    params = result.get("new_params", {})
    changed = [c.get("parameter", "") for c in changes]
    return f"applied:{len(changes)} [{','.join(changed)}]"


def _summarize_list_knowledge(result: dict) -> str:
    """list_knowledge 摘要"""
    count = result.get("total_count", 0)
    topics = result.get("topics", [])
    cats = {}
    for t in topics:
        cat = t.get("topic", "").split("/")[0]
        cats[cat] = cats.get(cat, 0) + 1
    cat_str = " ".join(f"{k}:{v}" for k, v in sorted(cats.items()))
    return f"{count}docs {cat_str}"


def _summarize_query_knowledge(result: dict) -> str:
    """query_knowledge 摘要"""
    if result.get("found"):
        topic = result.get("topic", "?")
        content = result.get("content", "")
        lines = content.count("\n")
        return f"{topic} ({lines}lines)"
    else:
        return f"NOT FOUND: {result.get('topic', '?')}"


def _summarize_search_knowledge(result: dict) -> str:
    """search_knowledge 摘要"""
    count = result.get("match_count", 0)
    kw = result.get("keyword", "")
    results = result.get("results", [])
    files = [r.get("file", "?") for r in results[:5]]
    return f"\"{kw}\":{count}results " + " ".join(files)


def _summarize_ssh_execute(result: dict) -> str:
    """ssh_execute 摘要"""
    if result.get("status") == "failed":
        return f"FAIL: {result.get('error', '')[:80]}"
    ec = result.get("exit_code", -1)
    stdout = result.get("stdout", "")
    stderr = result.get("stderr", "")
    stdout_lines = stdout.count("\n") if stdout else 0
    stderr_lines = stderr.count("\n") if stderr else 0
    return f"ec={ec} stdout={stdout_lines}lines stderr={stderr_lines}lines"


def _summarize_read_file(result: dict) -> str:
    """read_file 摘要"""
    if result.get("status") == "failed":
        return f"FAIL: {result.get('error', '')[:80]}"
    content = result if isinstance(result, str) else result.get("content", "")
    if isinstance(content, str):
        return f"{len(content.splitlines())}lines"
    return str(result)[:100]


def _summarize_check_remote_env(result: dict) -> str:
    """同 _summarize_remote_env"""
    return _summarize_remote_env(result)


def _summarize_validate_wrf(result: dict) -> str:
    """validate_wrf 摘要"""
    if result.get("status") == "failed":
        return f"FAIL: {result.get('error', '')[:80]}"
    domains = result.get("domains", result.get("results", {}))
    if isinstance(domains, dict):
        ok = sum(1 for v in domains.values() if v.get("exists", True))
        total = len(domains)
        return f"{ok}/{total}domains OK"
    return "done"


def _summarize_generate_plots(result: dict) -> str:
    """generate_plots 摘要"""
    if result.get("status") == "failed":
        return f"FAIL: {result.get('error', '')[:80]}"
    mode = result.get("mode", "catalog")
    prompts = result.get("prompts", {})
    summary = result.get("wrfout_summary", {})

    parts = [f"mode={mode}", f"{len(prompts)}prompts"]
    if mode == "recommend":
        recs = result.get("recommendations", [])
        parts.append(" ".join(r["id"] for r in recs[:3]))
    elif mode == "interactive":
        if result.get("category"):
            parts.append(f"cat:{result['category']}")
        else:
            cats = result.get("categories", [])
            parts.append(",".join(f"{c['cat'][:4]}({c['count']})" for c in cats))
    elif mode == "catalog":
        cats = result.get("catalog", [])
        parts.append(",".join(f"{c['category'][:4]}({c['count']})" for c in cats))
    # wrfout info
    domains = summary.get("domains", [])
    if domains:
        parts.append(f"d{'+'.join(str(d) for d in domains)}")
    return " ".join(parts)


# ── Q-Loop 摘要器 ─────────────────────────────────────────────────────────


def _summarize_diagnose_failure(result: dict) -> str:
    """diagnose_failure 摘要"""
    if result.get("status") == "error":
        return f"ERROR: {result.get('error', '')[:80]}"
    fixes = result.get("fixes", [])
    layer = result.get("layer", 0)
    needs_human = result.get("needs_human", False)
    needs_llm = result.get("needs_llm", False)
    parts = [f"L{layer}"]
    if needs_human:
        parts.append("HUMAN")
    if needs_llm:
        parts.append("LLM")
    if fixes:
        params = [f.get("parameter", "?") for f in fixes[:3]]
        parts.append(f"fix:{len(fixes)} [{','.join(params)}]")
    return " | ".join(parts)


def _summarize_diagnose_palm_log(result: dict) -> str:
    """diagnose_palm_log 摘要"""
    total = result.get("total_lines", 0)
    findings = result.get("findings", [])
    cfl = result.get("cfl_count", 0)
    parts = [f"{total}lines"]
    if cfl > 0:
        parts.append(f"CFLx{cfl}")
    if findings:
        sigs = [f.get("signature", "?") for f in findings[:3]]
        parts.append("found:" + ",".join(sigs))
    summary = result.get("summary", "")
    if summary and len(summary) < 100:
        parts.append(summary)
    return " | ".join(parts)


def _summarize_get_qloop_status(result: dict) -> str:
    """get_qloop_status 摘要"""
    plans = result.get("plans", {})
    parts = []
    for pid, p in plans.items():
        rc = p.get("retry_count", 0)
        mr = p.get("max_retries", 3)
        esc = "ESC" if p.get("escalated") else ""
        parts.append(f"{pid}:{rc}/{mr}{esc}")
    return " ".join(parts) if parts else "no active plans"


# ── PALM 摘要器 ───────────────────────────────────────────────────────────


def _summarize_download_palm_trial(result: dict) -> str:
    """download_palm_trial 摘要"""
    if result.get("status") in ("failed", "error"):
        return f"FAIL: {result.get('error', 'unknown')}"
    dl = result.get("downloaded", 0)
    total = result.get("total_remote", 0)
    files = result.get("files", [])
    palm_nc = [f for f in files if ".nc" in f]
    others = [f for f in files if ".nc" not in f]
    return f"{dl}/{total}files palm_nc={len(palm_nc)} other={len(others)}"


def _summarize_inspect_palm_output(result: dict) -> str:
    """inspect_palm_output 摘要"""
    if result.get("status") == "failed":
        return f"FAIL: {result.get('error', 'unknown')}"
    file = result.get("file", "?")
    size = result.get("size_readable", "")
    dims = result.get("dimensions", {})
    vars_found = result.get("vars_found", [])
    vars_missing = result.get("vars_missing", [])
    parts = [file]
    if size:
        parts.append(size)
    if dims:
        dim_str = ",".join(f"{k}={v}" for k, v in sorted(dims.items()))
        parts.append(dim_str)
    if vars_found:
        parts.append(f"vars={len(vars_found)}")
    if vars_missing:
        parts.append(f"miss:{','.join(vars_missing[:5])}")
    return " ".join(parts)


def _summarize_validate_palm_config(result: dict) -> str:
    """validate_palm_config 摘要。"""
    if result.get("status") in ("failed", "error"):
        errors = result.get("errors") or []
        detail = result.get("error") or (errors[0] if errors else "unknown")
        return f"FAIL: {str(detail)[:160]}"
    config = result.get("config_version") or {}
    return (
        f"PASS config={config.get('config_version_id', '?')} "
        f"status={config.get('lifecycle_status', '?')} "
        f"activated={bool(result.get('activated'))}"
    )


# ── 注册表 ─────────────────────────────────────────────────────────────────

_SUMMARIZERS: dict[str, callable] = {
    "check_remote_env": _summarize_remote_env,
    "check_env": _summarize_remote_env,
    "extract_metrics": _summarize_extract_metrics,
    "check_guard": _summarize_guard_check,
    "check_requirement": _summarize_requirement_check,
    "inspect_wrfout": _summarize_inspect_wrfout,
    "diagnose_rsl_log": _summarize_diagnose_rsl,
    "generate_namelist": _summarize_generate_namelist,
    "save_namelist_config": _summarize_save_namelist_config,
    "run_wrf": _summarize_run_wrf,
    "download_trial": _summarize_download_trial,
    "validate_namelist_config": _summarize_validate_namelist,
    "apply_changes": _summarize_apply_changes,
    "ssh_execute": _summarize_ssh_execute,
    "read_file": _summarize_read_file,
    "query_knowledge": _summarize_query_knowledge,
    "search_knowledge": _summarize_search_knowledge,
    "list_knowledge": _summarize_list_knowledge,
    "validate_wrf": _summarize_validate_wrf,
    "generate_plots": _summarize_generate_plots,
    # Q-Loop
    "diagnose_failure": _summarize_diagnose_failure,
    "diagnose_palm_log": _summarize_diagnose_palm_log,
    "get_qloop_status": _summarize_get_qloop_status,
    # PALM
    "validate_palm_config": _summarize_validate_palm_config,
    "download_palm_trial": _summarize_download_palm_trial,
    "inspect_palm_output": _summarize_inspect_palm_output,
}
