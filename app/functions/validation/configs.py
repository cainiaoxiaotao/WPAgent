"""阶段配置 — 定义各验证阶段 (WRF/PALM/WRF4PALM) 的检查项和参数。

设计:
  每个 stage 配置包含:
    - remote: 远端 CLI 检查项列表
    - local: 本地 xarray 检查项列表
    - file_pattern: 文件匹配规则
    - path_resolver: 路径解析逻辑
  新增 stage (如 wrf4palm) = 加一条配置，不改验证器执行逻辑。
"""

# ── 可用的检查项名称 (与 remote_checks.py / local_checks.py 的函数对应) ──

REMOTE_CHECKS = {
    "files_exist":        "ls 检查关键文件是否存在",
    "files_not_empty":    "stat -c%s 检查文件非空",
    "size_consistency":   "同域/同类文件大小偏差在合理范围内",
    "netcdf_structure":   "ncdump -h 检查 NetCDF 结构有效",
    "wrf_log_signal":     "rsl.error.0000 中搜索 CFL/NaN 等异常信号",
    "palm_log_signal":    "PALM MONITORING 日志中搜索确定性崩溃信号",
    "file_count_min":     "文件数 ≥ 最低预期 (基于 end_time / output_dt)",
    "netcdf_dims_stable": "各 time step 的维度是否一致",
}

LOCAL_CHECKS = {
    "files_exist":     "本地目录存在 wrfout 文件",
    "files_not_empty": "本地 wrfout 文件均非空",
    "file_count":      "wrfout 文件数量满足预期",
    "time_coverage":   "各 domain 时间轴一致且连续",
    "netcdf_structure":"抽样 wrfout 可由 xarray 打开",
    "netcdf_dims_stable":"同一 domain 的抽样文件维度稳定",
    "wrf_log_signal":  "本地 rsl 日志确认 WRF 成功结束",
    "xarray_open":     "xarray 可以正常打开文件",
    "vars_present":    "关键变量存在",
    "no_nan":          "数组值无 NaN/Inf",
    "not_all_zero":    "数组值不全为零 (静默崩溃检测)",
}

# ── Level 2 物理合理性检查 ────────────────────────────────────────────────

L2_CHECKS = {
    "profiles":    "垂直剖面检查（位温梯度、风速剖面、温度递减率）",
    "fluxes":      "地表通量方向检查（感热通量符号与量级）",
    "turbulence":  "TKE 量级和剖面检查",
}

# ── Level 3 交叉验证 ─────────────────────────────────────────────────────

L3_CHECKS = {
    "era5":          "WRF vs ERA5 再分析资料对比",
    "palm_vs_wrf":   "PALM vs WRF 对比",
    "custom":        "用户自定义数据对比（execute_python 结果）",
    "radar":         "WRF/PALM 风廓线 vs CDWL 激光雷达实测（站点位置 RMSE/BIAS/相关系数）",
}


def _wrf_path_resolver(wrf_config: dict, trial_index: int) -> dict:
    """解析 WRF trial 目录路径。

    Args:
        wrf_config: user_config.yaml 的 wrf 段
        trial_index: trial 编号

    Returns:
        {"trial_dir": str, "log_dir": str}
    """
    home = wrf_config.get("home", "/home/user/Project/20260506_WRFAuto_server")
    run_dir = wrf_config.get("wrf_run_dir", "WRF/test/em_real")
    trial_dir = f"{home}/{run_dir}/trial_{trial_index:03d}"
    return {
        "trial_dir": trial_dir,
        "log_dir": f"{home}/{run_dir}",  # rsl.error 在 run 目录
    }


STAGE_CONFIGS = {
    "wrf": {
        "label": "WRF 模拟输出",
        "remote": {
            "checks": [
                "files_exist",
                "files_not_empty",
                "size_consistency",
                "netcdf_structure",
                "netcdf_dims_stable",
                "wrf_log_signal",
            ],
            "file_pattern": "wrfout_d0{domain}_*",
            "log_files": ["rsl.error.0000", "rsl.out.0000"],
        },
        "local": {
            "checks": [
                "files_exist",
                "files_not_empty",
                "file_count",
                "time_coverage",
                "netcdf_structure",
                "netcdf_dims_stable",
                "vars_present",
                "no_nan",
                "wrf_log_signal",
            ],
            "expected_vars": ["T2", "U10", "V10", "PSFC", "XLAT", "XLONG"],
        },
        "path_resolver": _wrf_path_resolver,
        "path_resolver_deps": "wrf_config",  # 需要从 user_config.yaml 读取 wrf 段
    },
    "palm": {
        "label": "PALM 大涡模拟输出",
        "remote": {
            "checks": [
                "files_exist",
                "files_not_empty",
                "file_count_min",
                "netcdf_structure",
                "palm_log_signal",
            ],
            "file_pattern": "*.nc",
            "log_files": ["*_rc*", "wpagent_palmrun.log"],
        },
        "local": {
            "checks": [
                "xarray_open",
                "vars_present",
                "no_nan",
                "not_all_zero",
            ],
        },
    },
    "wrf4palm": {
        "label": "WRF4PALM 插值输出",
        "remote": {
            "checks": [
                "files_exist",
                "files_not_empty",
                "file_count_min",
                "netcdf_structure",
            ],
            "file_pattern": "*.nc",
            "log_files": [],
        },
        "local": {
            "checks": [
                "xarray_open",
                "vars_present",
                "no_nan",
                "not_all_zero",
            ],
        },
        # 路径解析器预留 — WRF4PALM 输出在 WRF4PALM 安装目录下
    },
}


def get_stage_config(stage: str) -> dict | None:
    """获取阶段配置, 不存在时返回 None。"""
    return STAGE_CONFIGS.get(stage)
