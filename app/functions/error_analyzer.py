"""工具错误分析器 — 自动分类错误、提供结构化修复建议。

为 LLM 提供决策支持，让 LLM 不必从原始错误文本中自己推理。
每个工具失败时调用 analyze_tool_error()，返回 category/severity/suggested_fix。

用途：
- run_wrf / check_wrf_job 失败 → 分析运行时崩溃
- validate_namelist_config 返回 errors → 分析配置问题
- check_remote_env 失败 → 分析环境问题
- download_trial / ssh_execute 失败 → 分析连接问题
"""

from __future__ import annotations

import re

# ── 错误分类 ──────────────────────────────────────────────────────────────

CFL_SIGNATURES = ["cfl", "blow", "exceeded", "unstable"]
MPI_SIGNATURES = ["mpi_abort", "mpi_err", "mpi_", "rank", "comm"]
SEGFAULT_SIGNATURES = ["segmentation fault", "sigsegv", "signal 11", "core dumped"]
NAN_SIGNATURES = ["nan", "floating point", "overflow", "inf"]
NETCDF_SIGNATURES = ["netcdf", "hdf5", "nf90", "nf_"]
FILE_SIGNATURES = ["file not found", "no such file", "cannot open", "missing"]
TIMEOUT_SIGNATURES = ["timeout", "timed out", "time out"]
PERMISSION_SIGNATURES = ["permission denied", "access denied"]
DISK_SIGNATURES = ["disk", "space", "no space", "quota"]
CONFIG_SIGNATURES = ["namelist", "invalid", "不合法的"]
SSH_SIGNATURES = ["connection refused", "connection reset", "connection failed",
                   "ssh", "paramiko", "authentication"]

# ── 工具特定错误分析 ──────────────────────────────────────────────────────


def analyze_run_wrf_error(error: str, context: dict | None = None) -> dict:
    """分析 run_wrf / check_wrf_job 失败。"""
    error_lower = error.lower()

    # 检查 rsl 日志中的崩溃模式
    if any(s in error_lower for s in CFL_SIGNATURES):
        return _make_result(
            category="cfl",
            severity="recoverable",
            suggested_fix="CFL 不稳定：减小 time_step 或增大网格尺寸",
            suggested_params=_suggest_cfl_fix(context),
            details=f"检测到 CFL 不稳定特征，建议将 time_step 减小到当前值的 1/2~1/3",
        )

    if any(s in error_lower for s in MPI_SIGNATURES):
        return _make_result(
            category="mpi",
            severity="recoverable",
            suggested_fix="MPI 错误：检查进程数是否超出可用核心，或 MPI 配置问题",
            suggested_params={},
            details="检查远程服务器核心数，确保 nio_tasks_per_group 设置合理",
        )

    if any(s in error_lower for s in SEGFAULT_SIGNATURES):
        return _make_result(
            category="memory",
            severity="recoverable",
            suggested_fix="段错误：可能是内存不足，尝试减少 MPI 进程数或减小网格",
            suggested_params={"nio_tasks_per_group": 0},
            details="段错误常见原因：内存不足、MPI 配置问题、数组越界",
        )

    if any(s in error_lower for s in NAN_SIGNATURES):
        return _make_result(
            category="numerical",
            severity="recoverable",
            suggested_fix="数值不稳定（NaN/溢出）：通常由 CFL 不稳定或物理方案不兼容引起",
            suggested_params={},
            details="建议先检查 time_step，然后检查物理方案组合是否兼容",
        )

    if any(s in error_lower for s in NETCDF_SIGNATURES):
        return _make_result(
            category="io",
            severity="recoverable",
            suggested_fix="NetCDF/HDF5 错误：检查 io_form 参数，必须使用 netCDF 经典格式（io_form=2）",
            suggested_params={
                "io_form_history": 2,
                "io_form_restart": 2,
                "io_form_input": 2,
                "io_form_boundary": 2,
            },
            details="服务器上的 NetCDF 库不支持 HDF5 格式，必须使用 netCDF 经典格式",
        )

    if any(s in error_lower for s in FILE_SIGNATURES):
        return _make_result(
            category="file_missing",
            severity="fatal",
            suggested_fix="文件缺失：检查输入数据路径和 namelist 中的文件名",
            suggested_params={},
            needs_human=True,
            details="WRF 找不到必要的输入文件，请检查数据是否已上传、路径是否正确",
        )

    # 检查 rsl 日志中的特定崩溃行
    crash_patterns = [
        (r"FATAL", "fatal_error", "请查看 FATAL 之后的错误描述行"),
        (r"input_wrf", "real_error", "检查 met_em 数据或 num_metgrid_levels 设置"),
        (r"d01.*interpolat", "nest_error", "检查嵌套配置和父域数据"),
    ]
    for pattern, cat, fix in crash_patterns:
        if re.search(pattern, error_lower):
            return _make_result(
                category=cat,
                severity="recoverable",
                suggested_fix=fix,
                suggested_params={},
            )

    return _make_result(
        category="unknown_runtime",
        severity="recoverable",
        suggested_fix="无法自动识别错误类型，建议先调用 diagnose_rsl_log 诊断 RSL 日志",
        suggested_params={},
        needs_human=False,
        details="运行时错误未匹配已知模式，需要进一步诊断",
    )


def analyze_validate_error(errors: list[str], context: dict | None = None) -> dict:
    """分析 validate_namelist_config 的校验错误。"""
    if not errors:
        return _make_result(
            category="no_error",
            severity="ok",
            suggested_fix="",
            suggested_params={},
        )

    all_errors = " ".join(errors).lower()
    suggested_params = {}
    fix_messages = []

    # 嵌套对齐
    if "对齐" in all_errors or "e_we" in all_errors:
        fix_messages.append("嵌套对齐错误：调整 e_we/e_sn 使其满足 (N-1)%ratio==0")
        # 从错误信息提取域编号和比值
        for err in errors:
            m = re.search(r'd0(\d+).*?ratio.*?(\d+)', err)
            if m:
                dom = int(m.group(1))
                ratio = int(m.group(2))
                # 读取当前参数，计算正确的对齐值
                pass

    # PBL-SFCLAY 配对
    if "不配对" in all_errors or "pbl" in all_errors:
        fix_messages.append("PBL-SFCLAY 配对错误：查阅知识库 physics/scheme_combinations 获取正确配对")
        for err in errors:
            m = re.search(r'd0(\d+).*?(\d+).*?(\d+)', err)
            if m:
                suggested_params["sf_sfclay_physics"] = int(m.group(2))

    # time_step
    if "time_step" in all_errors or "稳定性" in all_errors:
        fix_messages.append("time_step 过大：根据 dx 调整，建议 time_step ≤ 4×dx(km)")
        if context and "dx" in context:
            dx_list = context["dx"]
            if isinstance(dx_list, list) and dx_list:
                suggested_params["time_step"] = int(dx_list[0] / 1000 * 4)

    # 嵌套超出边界
    if "超出" in all_errors:
        fix_messages.append("嵌套域超出父域边界：减小嵌套域尺寸或调整起始位置")
        suggested_params["feedback"] = 0  # 关闭 feedback 可缓解

    # 比值偶数
    if "偶数" in all_errors:
        fix_messages.append("parent_grid_ratio 必须为奇数，请使用 3 或 5")

    return _make_result(
        category="config",
        severity="recoverable",
        suggested_fix="；".join(fix_messages) or "配置校验失败，请逐条修复错误",
        suggested_params=suggested_params,
        details=f"共 {len(errors)} 项校验错误",
    )


def analyze_ssh_error(error: str, context: dict | None = None) -> dict:
    """分析 SSH 连接或执行错误。"""
    error_lower = error.lower()

    if "connection refused" in error_lower:
        return _make_result(
            category="ssh_connection",
            severity="fatal",
            suggested_fix="SSH 连接被拒绝，请检查服务器是否在线、SSH 端口是否正确",
            suggested_params={},
            needs_human=True,
            details="sshd 可能未运行或端口不通",
        )

    if "authentication" in error_lower or "permission denied" in error_lower:
        return _make_result(
            category="ssh_auth",
            severity="fatal",
            suggested_fix="SSH 认证失败，请检查 SSH key 和用户名配置",
            suggested_params={},
            needs_human=True,
        )

    if "timeout" in error_lower or "timed out" in error_lower:
        return _make_result(
            category="ssh_timeout",
            severity="recoverable",
            suggested_fix=f"SSH 连接超时，命令执行时间可能过长，尝试增加 timeout 或简化操作",
            suggested_params={},
            needs_human=False,
        )

    if "host key" in error_lower:
        return _make_result(
            category="ssh_hostkey",
            severity="fatal",
            suggested_fix="SSH host key 变更，需要手动更新 known_hosts",
            suggested_params={},
            needs_human=True,
        )

    return _make_result(
        category="ssh_unknown",
        severity="recoverable",
        suggested_fix="SSH 操作失败，建议重试或手动检查服务器状态",
        suggested_params={},
    )


def analyze_download_error(error: str, context: dict | None = None) -> dict:
    """分析 download_trial 错误。"""
    error_lower = error.lower()

    if "不存在" in error_lower or "missing" in error_lower or "trial" in error_lower:
        return _make_result(
            category="file_missing",
            severity="fatal",
            suggested_fix="远程 trial 目录不存在，请先确认 run_wrf 已完成",
            suggested_params={},
            needs_human=False,
        )

    if "tar" in error_lower:
        return _make_result(
            category="archive_error",
            severity="recoverable",
            suggested_fix="打包/解压错误，尝试重新下载",
            suggested_params={},
        )

    return _make_result(
        category="download_unknown",
        severity="recoverable",
        suggested_fix="下载失败，建议重试或检查磁盘空间",
        suggested_params={},
    )


# ── 通用入口 ──────────────────────────────────────────────────────────────


def analyze_tool_error(
    tool_name: str,
    error: str,
    context: dict | None = None,
) -> dict:
    """分析工具错误并提供结构化修复建议。

    Args:
        tool_name: 失败的工具名（如 "run_wrf", "validate_namelist_config"）
        error: 错误信息字符串（可从工具返回的 JSON 的 "error" 字段获取）
        context: 可选上下文信息，包含当前参数等

    Returns:
        dict:
            category: 错误分类
            severity: "fatal" | "recoverable" | "warning" | "ok"
            suggested_fix: 供 LLM 阅读的修复建议文本
            suggested_params: 建议修改的参数 {key: value}
            needs_human: 是否需要人工介入
            details: 详细说明
    """
    if not error:
        return _make_result(category="no_error", severity="ok",
                            suggested_fix="", suggested_params={})

    # 按工具名分发
    if tool_name in ("run_wrf", "check_wrf_job"):
        return analyze_run_wrf_error(error, context)

    elif tool_name in ("validate_namelist_config",):
        errors_list = context.get("errors", [error]) if context else [error]
        if isinstance(errors_list, str):
            errors_list = [errors_list]
        return analyze_validate_error(errors_list, context)

    elif tool_name in ("ssh_execute", "check_remote_env"):
        return analyze_ssh_error(error, context)

    elif tool_name in ("download_trial",):
        return analyze_download_error(error, context)

    elif tool_name in ("generate_namelist",):
        return analyze_generate_namelist_error(error, context)

    else:
        return _make_result(
            category="unknown",
            severity="recoverable",
            suggested_fix="无法自动分析此工具的错误，建议查看返回的详细信息",
            suggested_params={},
        )


def analyze_generate_namelist_error(error: str, context: dict | None = None) -> dict:
    """分析 generate_namelist 失败。"""
    error_lower = error.lower()

    if "场景预设" in error and "不存在" in error:
        return _make_result(
            category="scenario_missing",
            severity="recoverable",
            suggested_fix="场景预设不存在，请改用完整参数或 list_knowledge 查看可用预设",
            suggested_params={},
            needs_human=False,
        )

    if "缺少必填参数" in error:
        # 提取缺失的参数
        m = re.search(r'\[(.*?)\]', error)
        missing = m.group(1) if m else "未知"
        return _make_result(
            category="missing_params",
            severity="recoverable",
            suggested_fix=f"缺少必填参数：{missing}，请补充后再试",
            suggested_params={},
            needs_human=False,
        )

    if "JSON 解析失败" in error_lower or "json" in error_lower:
        return _make_result(
            category="invalid_json",
            severity="recoverable",
            suggested_fix="params_json 格式错误，请确保是有效的 JSON 字符串",
            suggested_params={},
        )

    return _make_result(
        category="unknown_config",
        severity="recoverable",
        suggested_fix="namelist 生成失败，请检查参数是否正确",
        suggested_params={},
    )


# ── 辅助函数 ──────────────────────────────────────────────────────────────


def _make_result(
    category: str,
    severity: str,
    suggested_fix: str,
    suggested_params: dict,
    details: str = "",
    needs_human: bool = False,
) -> dict:
    return {
        "category": category,
        "severity": severity,
        "suggested_fix": suggested_fix,
        "suggested_params": suggested_params,
        "needs_human": needs_human,
        "details": details,
    }


def _suggest_cfl_fix(context: dict | None) -> dict:
    """根据 CFL 错误上下文建议参数调整。"""
    if not context:
        return {}
    params = {}

    dx_list = context.get("dx", [])
    if isinstance(dx_list, list) and dx_list:
        current_ts = context.get("time_step", None)
        # 保守建议：time_step = 4 * dx_min_km
        dx_min_km = min(dx_list) / 1000
        suggested_ts = int(dx_min_km * 4)
        if current_ts is None or suggested_ts < current_ts:
            params["time_step"] = suggested_ts

    return params


# ── 与现有 diagnose_rsl_log 的集成 ───────────────────────────────────────


def enhance_rsl_diagnosis(rsl_analysis: dict) -> dict:
    """增强 diagnose_rsl_log 的返回结果，添加参数修复建议。

    接受 diagnose_rsl_log 的返回 dict，在其基础上添加 suggested_params。
    """
    result = dict(rsl_analysis)
    findings = result.get("findings", [])
    suggested_params = {}

    for finding in findings:
        sig = finding.get("signature", "")
        if sig == "CFL 不稳定":
            suggested_params["time_step"] = "减小到当前值的 1/2 或根据 dx 重新计算"
        elif sig == "HDF5/NetCDF 错误":
            suggested_params.update({
                "io_form_history": 2,
                "io_form_restart": 2,
                "io_form_input": 2,
                "io_form_boundary": 2,
            })
        elif sig == "内存不足":
            suggested_params["nio_tasks_per_group"] = 0

    if suggested_params:
        result["suggested_params"] = suggested_params
        result["suggested_fix_summary"] = (
            f"建议修改参数: {', '.join(f'{k}={v}' for k, v in suggested_params.items())}"
        )

    return result


def enhance_palm_diagnosis(palm_analysis: dict) -> dict:
    """增强 diagnose_palm_log 的返回结果，添加 PALM 参数修复建议。

    接受 diagnose_palm_log 的返回 dict，在其基础上添加 suggested_params。
    """
    result = dict(palm_analysis)
    findings = result.get("findings", [])
    suggested_params = {}

    for finding in findings:
        sig = finding.get("signature", "")

        if sig == "湍流崩溃":
            suggested_params["dt"] = "减小到当前值的 1/2"
            suggested_params["roughness_length"] = "增大摩擦（如 z0 从 0.1 到 0.2）"
        elif sig == "CFL 不稳定":
            suggested_params["dt"] = "减小到当前值的 1/2 或根据 dx 重新计算"
        elif sig == "内存不足":
            suggested_params["nx"] = "减小网格数或增加并行进程数"
            suggested_params["nz"] = "减少垂向层数"
        elif sig == "垂向网格问题":
            suggested_params["dz_stretch_factor"] = "减小拉伸因子（如从 1.08 到 1.05）"
            suggested_params["dz_stretch_level"] = "提高拉伸起始高度"

    if suggested_params:
        result["suggested_params"] = suggested_params
        result["suggested_fix_summary"] = (
            f"建议修改参数: {', '.join(f'{k}={v}' for k, v in suggested_params.items())}"
        )

    return result
