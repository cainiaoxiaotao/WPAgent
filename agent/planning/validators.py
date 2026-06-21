"""decompose_task 步骤校验器。

三层校验：
  A. 工具名校验 — name 必须在已注册的工具列表中
  B. 互斥校验 — WRF/PALM 工具不能混入对方流程
  C. 前置依赖校验 — 步骤顺序必须满足固化约束

所有校验函数返回 {"valid": true/false, "errors": [...], "warnings": [...]}。
不抛异常，LLM 根据 errors 自行修正。
"""

from __future__ import annotations

# ── 已知工具列表（运行时会被 update_tool_list 覆盖） ──────────────

_KNOWN_TOOLS: set[str] = {
    # WRF
    "run_wrf", "extract_metrics", "check_guard", "check_requirement",
    "generate_plots", "validate_output", "apply_changes", "generate_namelist",
    "validate_namelist_config", "check_remote_env", "download_trial",
    "check_wrf_job", "list_trials", "cleanup_trials", "inspect_wrfout",
    "diagnose_rsl_log",
    # Knowledge
    "query_knowledge", "search_knowledge", "write_experience", "list_knowledge",
    # Data
    "check_data_source", "upload_data",
    # Debug
    "read_file", "ssh_execute",
    # Execution
    "execute_python",
    # Planning
    "decompose_task", "update_step_status", "get_plan_status", "reflect_on_completion",
    # Q-Loop
    "diagnose_failure", "get_qloop_status", "diagnose_palm_log",
    # Evolution
    "list_evolution_candidates", "list_skills", "match_skills",
    "evaluate_evolution_candidate",
    # PALM
    "check_palm_env", "generate_palm_namelist", "run_palm", "check_palm_job",
    "download_palm_trial", "inspect_palm_output",
    "generate_palmpy_config", "generate_wrf4palm_config",
    "check_palm_data", "run_palmpy", "run_wrf4palm",
    "download_dem_srtm", "download_landuse_esri", "download_building_osm",
    "clip_raster", "reproject_vector", "upload_palm_data",
    "download_palm_trial", "inspect_palm_output", "validate_palm_output",
    "validate_palm_era5",
    # WRF4PALM
    "list_wrf_trials", "prepare_wrf4palm_data",
    # 数据源注册表
    "list_sources", "inspect_source", "fetch_data", "register_source",
    # 雷达
    "register_radar_source", "convert_radar_to_obs", "prepare_radar_obsgrid",
    # 数据下载
    "download_wrf_input", "check_download_progress", "list_download_jobs",
    # 联网搜索
    "web_search", "fetch_webpage", "browser_read_page",
}

# ── 按领域分类（用于互斥校验） ────────────────────────────────────

_WRF_TOOLS: set[str] = {
    "run_wrf", "extract_metrics", "check_guard", "check_requirement",
    "generate_plots", "validate_output", "apply_changes", "generate_namelist",
    "validate_namelist_config", "check_remote_env", "download_trial",
    "check_wrf_job", "list_trials", "cleanup_trials", "inspect_wrfout",
    "diagnose_rsl_log",
    "upload_data", "check_data_source",
    "execute_python", "reflect_on_completion",
    # Q-Loop
    "diagnose_failure", "get_qloop_status", "diagnose_palm_log",
}

_PALM_TOOLS: set[str] = {
    "generate_palmpy_config", "generate_wrf4palm_config", "generate_palm_namelist",
    "check_palm_data", "run_palmpy", "run_wrf4palm",
    "run_palm", "check_palm_job", "check_palm_env",
    "download_palm_trial", "inspect_palm_output", "validate_palm_output",
    "validate_palm_era5", "download_dem_srtm", "download_landuse_esri",
    "download_building_osm", "clip_raster", "reproject_vector", "upload_palm_data",
    "list_wrf_trials", "prepare_wrf4palm_data",
    # 数据源注册表
    "list_sources", "inspect_source", "fetch_data", "register_source",
    # 雷达
    "register_radar_source", "convert_radar_to_obs", "prepare_radar_obsgrid",
    # Q-Loop 工具
    "diagnose_palm_log", "diagnose_failure", "get_qloop_status",
    # 共享工具（同时出现在 WRF 和 PALM 工具集中，避免互斥误报）
    "check_guard", "check_requirement", "generate_plots", "execute_python",
    "validate_output", "reflect_on_completion",
}

# ── 前置依赖约束 ─────────────────────────────────────────────────

_PRECEDENCE_RULES: list[tuple[str, str, str]] = [
    # (前置工具, 后续工具, 说明)
    ("generate_namelist", "validate_namelist_config", "校验必须在配置生成之后"),
    ("validate_namelist_config", "run_wrf", "WRF 运行必须在配置校验通过之后"),
    ("run_wrf", "download_trial", "下载必须在 WRF 运行之后"),
    ("download_trial", "extract_metrics", "指标提取必须在下载之后"),
    ("download_trial", "generate_plots", "绘图建议必须在下载之后"),
    ("generate_plots", "execute_python", "绘图代码执行必须在获取绘图建议之后"),
    ("download_trial", "check_guard", "护栏检查必须在下载之后"),
    ("download_trial", "check_requirement", "需求检查必须在下载之后"),
    ("check_remote_env", "run_wrf", "环境检查必须在 WRF 运行之前"),
    ("validate_output", "extract_metrics", "WRF 验证必须在指标提取之前"),
    # PALMPY
    ("generate_palmpy_config", "run_palmpy", "PALMPY 配置必须在执行之前生成"),
    ("download_dem_srtm", "upload_palm_data", "GIS 数据下载后才能上传到远程"),
    ("download_landuse_esri", "upload_palm_data", "土地利用下载后才能上传"),
    ("download_building_osm", "upload_palm_data", "建筑物下载后才能上传"),
    # PALM 模拟
    ("check_palm_env", "generate_palm_namelist", "环境检查必须在生成配置之前"),
    ("generate_palm_namelist", "run_palm", "配置必须在 PALM 运行之前生成"),
    ("run_palm", "check_palm_job", "PALM 必须在轮询之前启动"),
    ("check_palm_job", "validate_output", "作业完成才能验证"),
    ("download_palm_trial", "inspect_palm_output", "PALM 检查必须在下载之后"),
    ("download_palm_trial", "validate_output", "PALM 本地验证必须在下载之后"),
    ("inspect_palm_output", "validate_output", "PALM 检查通过后才能做 L2 验证"),
    ("download_palm_trial", "check_guard", "PALM 护栏检查必须在下载之后"),
    ("download_palm_trial", "check_requirement", "PALM 需求检查必须在下载之后"),
    ("download_palm_trial", "generate_plots", "PALM 绘图必须在下载之后"),
    ("check_guard", "generate_plots", "护栏通过后才能绘图"),
    ("check_requirement", "generate_plots", "需求通过后才能绘图"),
    # ── WRF 验证门控（WRF 验证必须在 WRF4PALM 之前） ──
    ("validate_output", "list_wrf_trials", "WRF 验证通过后才能选择 WRF trial 做 WRF4PALM"),
    ("validate_output", "prepare_wrf4palm_data", "WRF 验证通过后才能准备 WRF4PALM 数据"),
    ("validate_output", "run_wrf4palm", "WRF 验证通过后才能执行 WRF4PALM 插值"),
    # ── WRF4PALM → PALM 顺序 ──
    ("run_wrf4palm", "check_palm_env", "WRF4PALM 完成后才能检查 PALM 环境"),
    ("run_wrf4palm", "generate_palm_namelist", "WRF4PALM 完成后才能生成 PALM namelist"),
]

def update_tool_list(tools: list[str] | set[str]):
    """供外部更新已知工具列表（运行时从上到下传入所有工具名）。"""
    global _KNOWN_TOOLS, _WRF_TOOLS, _PALM_TOOLS
    _KNOWN_TOOLS = set(tools)
    # WRF/PALM 分类需要手动维护，不从工具列表自动推断


# ── A. 工具名校验 ──────────────────────────────────────────────────


def validate_tool_names(steps: list[dict]) -> dict:
    """检查每个步骤的 name 是否在已知工具列表中。"""
    errors = []
    warnings = []
    for s in steps:
        name = s.get("name", "").strip()
        if not name:
            errors.append({"step": s.get("step", "?"), "message": "步骤缺少 name 字段"})
        elif name not in _KNOWN_TOOLS:
            errors.append({
                "step": s.get("step", "?"),
                "message": f"未知工具名 '{name}'，不在已注册工具列表中",
            })
    # 对不是错误的未注册工具给出警告
    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


# ── B. 互斥校验 ──────────────────────────────────────────────────


def validate_mutual_exclusion(steps: list[dict], plan_type: str = "") -> dict:
    """检查 WRF/PALM 工具是否互相混入。

    Args:
        steps: 步骤列表
        plan_type: 计划类型标记，''=未知, 'wrf'=纯WRF, 'palm'=纯PALM, 'wrf_palm'=耦合
    """
    errors = []
    step_names = {s.get("name", "") for s in steps if s.get("name")}

    # 检测实际使用了哪些类工具
    has_wrf = bool(step_names & _WRF_TOOLS)
    has_palm = bool(step_names & _PALM_TOOLS)

    # 纯 PALM 模式下出现 WRF 工具
    if plan_type == "palm" and has_wrf:
        wrf_found = step_names & _WRF_TOOLS
        errors.append({
            "message": f"纯 PALM 模式不应包含 WRF 工具: {', '.join(sorted(wrf_found))}"
        })

    # 纯 WRF 模式下出现 PALM 工具
    if plan_type == "wrf" and has_palm:
        palm_found = step_names & _PALM_TOOLS
        errors.append({
            "message": f"纯 WRF 模式不应包含 PALM 工具: {', '.join(sorted(palm_found))}"
        })

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": [],
    }


# ── C. 前置依赖校验 ──────────────────────────────────────────────


def validate_prerequisites(steps: list[dict]) -> dict:
    """检查步骤顺序是否满足固化前置依赖约束。

    只检查两个工具都出现在步骤中的情况，缺某一方时不报错。
    """
    errors = []
    warnings = []

    # 构建工具名 → 首次出现顺序的映射
    name_order: dict[str, int] = {}
    for i, s in enumerate(steps):
        name = s.get("name", "")
        if name and name not in name_order:
            name_order[name] = i

    for before, after, reason in _PRECEDENCE_RULES:
        if before in name_order and after in name_order:
            if name_order[before] >= name_order[after]:
                errors.append({
                    "before": before,
                    "after": after,
                    "message": f"'{before}' 必须在 '{after}' 之前 — {reason}",
                })

    # 检查 check_remote_env 是否出现在第 1 步
    if "check_remote_env" in name_order and name_order["check_remote_env"] != 0:
        warnings.append({
            "message": "check_remote_env 不在第 1 步位置（当前第 {} 步），建议环境预检前置".format(
                name_order["check_remote_env"] + 1
            ),
        })

    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings,
    }


# ── 主入口 ──────────────────────────────────────────────────────


def validate_plan_steps(steps: list[dict], plan_type: str = "") -> dict:
    """对 decompose_task 的 steps 做三层校验。

    Args:
        steps: 步骤列表，每项含 name、description
        plan_type: 计划类型标记

    Returns:
        {"valid": bool, "errors": [...], "warnings": [...]}
        任意一层不通过时 valid=false，LLM 看到 errors 后修正重试。
    """
    all_errors = []
    all_warnings = []

    # A. 工具名校验
    r1 = validate_tool_names(steps)
    all_errors.extend(r1["errors"])
    all_warnings.extend(r1["warnings"])

    # B. 互斥校验
    r2 = validate_mutual_exclusion(steps, plan_type)
    all_errors.extend(r2["errors"])
    all_warnings.extend(r2["warnings"])

    # C. 前置依赖校验
    r3 = validate_prerequisites(steps)
    all_errors.extend(r3["errors"])
    all_warnings.extend(r3["warnings"])

    return {
        "valid": len(all_errors) == 0,
        "errors": all_errors,
        "warnings": all_warnings,
    }
