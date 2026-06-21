"""验证工具 — Level 1 数据完整性验证。

工具:
  validate_output(stage, trial_index, scope, stage_params)
    → 统一验证入口, 覆盖 WRF / PALM / (预留 WRF4PALM)

验证流程:
  validate_output()
    ├─ 加载阶段配置 (stage → config)
    ├─ remote scope: SSH → CLI 检查 (ncdump/ls/stat/grep)
    └─ local scope: 本地 → xarray 检查 (变量/NaN/全零)
"""

from __future__ import annotations

import json
from pathlib import Path

from agno.tools import tool
from agent.output import log_tool

_V4_ROOT = Path(__file__).resolve().parent.parent.parent

# ── 验证引擎导入 ──────────────────────────────────────────────────────

from app.functions.validation import (
    run_remote_checks,
    run_local_checks,
    diagnose,
    build_report,
    get_stage_config,
    run_l2_checks,
    run_l3_checks,
)


# ── 工具 Schema ───────────────────────────────────────────────────────

VALIDATE_OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "stage": {
            "type": "string",
            "enum": ["wrf", "palm"],
            "description": "验证阶段: wrf (WRF 模拟输出) / palm (PALM 大涡模拟输出)",
        },
        "scope": {
            "type": "string",
            "enum": ["remote", "local"],
            "description": (
                "验证范围:\n"
                "  - level=1: remote (远端 SSH CLI) / local (本地 xarray)\n"
                "  - level=2: 忽略 scope, 始终 local (需要 local_file)"
            ),
        },
        "trial_index": {
            "type": "integer",
            "description": "trial 编号",
        },
        "level": {
            "type": "integer",
            "description": "验证等级: 1=数据完整性 (默认) / 2=物理合理性 / 3=交叉验证",
            "default": 1,
        },
        "params_json": {
            "type": "string",
            "description": (
                "可选参数 JSON:\n"
                '  - expected_vars: list[str]  — 期望的关键变量列表 (默认 PALM 标准变量)\n'
                '  - expected_domains: list[int] — 期望的 WRF 域 (默认检测实际存在的域)\n'
                '  - expected_files: int — 最低文件数预期 (默认根据 stage 取合理值)\n'
                '  - local_file: str — local 检查时指定 .nc 文件路径\n'
                '  - checks: list[str] — L2 检查项: profiles, fluxes, turbulence; L3 检查项: surface_temperature, surface_wind, wind_profiles\n'
                '  - obs_path: str — L3 参考数据文件路径 (ERA5 .nc / WRF wrfout)\n'
                '  - check_type: str — L3 对比模式: era5 (WRF默认), palm_vs_wrf (PALM默认), radar (雷达FDDA), custom\n'
                '  - domain: int — L3 ERA5 模式时的 WRF 域编号 (默认 1)\n'
                '  - thresholds: dict — L3 阈值覆盖 (如 {"t2_mae": [2.0, 4.0]})\n'
                '  - results_file: str — L3 custom 模式时, execute_python 产出的结果 JSON 路径\n'
            ),
        },
    },
    "required": ["stage", "scope", "trial_index"],
}


@tool(name="validate_output", show_result=True)
@log_tool("模拟输出验证 (L1/L2/L3)")
def _handle_validate_output(
    stage: str,
    scope: str,
    trial_index: int,
    level: int = 1,
    params_json: str = "",
) -> str:
    """验证指定阶段的模拟输出数据完整性 (Level 1)、物理合理性 (Level 2) 或交叉验证 (Level 3)。

    Level 1 — 数据完整性:
      远程验证 (scope=remote):
        - WRF: 检查 wrfout 文件存在性、大小、ncdump 结构、rsl 日志异常
        - PALM: 检查 .nc 文件存在性、数量、ncdump 结构、RUN_CONTROL 异常
      本地验证 (scope=local):
        - PALM: xarray 打开、变量存在、NaN/Inf、全零检测

    Level 2 — 物理合理性:
      始终在本地执行, 使用 xarray 分析已下载的 NetCDF 文件。
      结果三级判定: plausible / questionable / implausible
      检查项: profiles (垂直剖面), fluxes (通量方向), turbulence (TKE 量级)

    Level 3 — 交叉验证:
      将模拟输出与参考数据对比。三种 check_type:
        - era5 (WRF默认): T2 vs t2m, U10/V10 vs u10/v10, 风廓线
        - palm_vs_wrf (PALM默认): PALM 平均风廓线/位温 vs WRF
        - custom: 通过 execute_python 自定义分析
      结果同样三级判定, 阈值可通过 params_json.thresholds 覆盖
    """
    # ── 1. 参数解析 ──────────────────────────────────────────────────
    stage = stage.lower().strip()
    if stage not in ("wrf", "palm"):
        return json.dumps({"status": "failed", "error": f"不支持的阶段: {stage}"}, ensure_ascii=False)

    if scope not in ("remote", "local"):
        return json.dumps({"status": "failed", "error": f"不支持的 scope: {scope}"}, ensure_ascii=False)

    if trial_index < 1:
        return json.dumps({"status": "failed", "error": "trial_index 必须 >= 1"}, ensure_ascii=False)

    stage_params = {}
    if params_json:
        try:
            stage_params = json.loads(params_json)
        except json.JSONDecodeError as e:
            return json.dumps({"status": "failed", "error": f"params_json 解析失败: {e}"}, ensure_ascii=False)

    stage_config = get_stage_config(stage)
    if not stage_config:
        return json.dumps({"status": "failed", "error": f"阶段配置不存在: {stage}"}, ensure_ascii=False)

    # ── 2a. level=2: 物理合理性验证 (始终 local) ─────────────────
    if level == 2:
        local_file = stage_params.get("local_file", "")
        if not local_file:
            return json.dumps({
                "status": "failed",
                "error": "Level 2 需要指定 params_json 中的 local_file 参数",
            }, ensure_ascii=False)

        local_path = Path(local_file)
        if not local_path.exists():
            return json.dumps({
                "status": "failed",
                "error": f"本地文件不存在: {local_file}",
            }, ensure_ascii=False)

        l2_checks = stage_params.get("checks", None)
        check_results = run_l2_checks(local_file, stage, stage_config, l2_checks)
        check_dir = {"trial_dir": str(local_path.parent)}

        # L2 不经过 diagnose (物理规则不同于 L1 fix 规则)
        implausible = [r for r in check_results if r.get("plausibility") == "implausible"]
        overall_passed = len(implausible) == 0

        extra = {
            "stage_label": stage_config.get("label", stage),
            "check_dir": str(local_path.parent),
        }
        if stage_params:
            extra["params"] = stage_params

        report = build_report(
            stage=stage,
            scope="local",
            trial_index=trial_index,
            check_results=check_results,
            overall_passed=overall_passed,
            extra=extra,
            level=2,
        )
        return report

    # ── 2c. level=3: 交叉验证 (始终 local) ──────────────────────────
    if level == 3:
        local_file = stage_params.get("local_file", "")
        check_type = stage_params.get("check_type", "era5" if stage == "wrf" else "palm_vs_wrf")
        obs_path = stage_params.get("obs_path", "")
        results_file = stage_params.get("results_file", "")

        if not local_file:
            return json.dumps({
                "status": "failed",
                "error": "Level 3 需要指定 local_file 参数",
            }, ensure_ascii=False)

        if check_type != "custom" and not obs_path:
            return json.dumps({
                "status": "failed",
                "error": f"Level 3 ({check_type}) 需要 obs_path 参数",
            }, ensure_ascii=False)

        local_path = Path(local_file)
        if not local_path.exists():
            return json.dumps({
                "status": "failed",
                "error": f"模拟文件不存在: {local_file}",
            }, ensure_ascii=False)

        if check_type != "custom":
            obs_path_obj = Path(obs_path)
            if not obs_path_obj.exists():
                return json.dumps({
                    "status": "failed",
                    "error": f"参考数据文件不存在: {obs_path}",
                }, ensure_ascii=False)

        check_results = run_l3_checks(
            sim_path=local_file,
            obs_path=obs_path,
            stage=stage,
            stage_config=stage_config,
            check_type=check_type,
            checks=stage_params.get("checks"),
            domain=stage_params.get("domain", 1),
            thresholds=stage_params.get("thresholds"),
            results_file=results_file,
        )

        implausible = [r for r in check_results if r.get("plausibility") == "implausible"]
        overall_passed = len(implausible) == 0

        extra = {
            "stage_label": stage_config.get("label", stage),
            "check_type": check_type,
            "sim_file": local_file,
            "obs_file": obs_path or "custom",
        }
        if stage_params:
            extra["params"] = stage_params

        report = build_report(
            stage=stage,
            scope="local",
            trial_index=trial_index,
            check_results=check_results,
            overall_passed=overall_passed,
            extra=extra,
            level=3,
        )
        return report

    # ── 3a. scope=remote: 远端 CLI 验证 ────────────────────────────
    if scope == "remote":
        try:
            if stage == "wrf":
                exe, check_dir = _connect_wrf(trial_index)
            else:
                exe, check_dir = _connect_palm(trial_index)
        except Exception as e:
            return json.dumps({
                "status": "failed",
                "error": f"SSH 连接或路径解析失败: {e}",
            }, ensure_ascii=False)

        # 应用 stage_params 到配置 (如 expected_files)
        remote_config = dict(stage_config)
        if "expected_files" in stage_params:
            remote_config.setdefault("remote", {})["min_expected"] = stage_params["expected_files"]

        check_results = run_remote_checks(exe, stage, check_dir, stage_config)

    # ── 3. scope=local: 本地 xarray 验证 ────────────────────────────
    else:
        local_file = stage_params.get("local_file", "")
        if not local_file:
            return json.dumps({
                "status": "failed",
                "error": "local scope 需要指定 params_json 中的 local_file 参数",
            }, ensure_ascii=False)

        local_path = Path(local_file)
        if not local_path.exists():
            return json.dumps({
                "status": "failed",
                "error": f"本地文件不存在: {local_file}",
            }, ensure_ascii=False)

        # 应用 stage_params
        local_config = dict(stage_config)
        if "expected_vars" in stage_params:
            local_config.setdefault("local", {})["expected_vars"] = stage_params["expected_vars"]

        check_results = run_local_checks(local_file, stage, stage_config)
        check_dir = {"trial_dir": str(local_path.parent)}

    # ── 4. 诊断 ─────────────────────────────────────────────────────
    enriched = diagnose(stage, check_results)

    # ── 5. 整体判定 ─────────────────────────────────────────────────
    passed = all(r.get("passed", False) for r in enriched)
    # 允许 pass-with-warning: 只有明确 failed 才算不通过
    ambiguous = ["not_all_zero", "size_consistency"]
    failed = [r for r in enriched if not r.get("passed", True) and r["check_name"] not in ambiguous]

    overall_passed = len(failed) == 0

    # ── 6. 构建报告 ─────────────────────────────────────────────────
    extra = {
        "stage_label": stage_config.get("label", stage),
        "check_dir": check_dir.get("trial_dir", ""),
    }
    if stage_params:
        extra["params"] = stage_params

    report = build_report(
        stage=stage,
        scope=scope,
        trial_index=trial_index,
        check_results=enriched,
        overall_passed=overall_passed,
        extra=extra,
    )

    return report


# ── SSH 连接辅助 ──────────────────────────────────────────────────────


def _connect_wrf(trial_index: int, case_id: str = ""):
    """WRF 验证用 SSH 连接 + 路径解析。

    支持新路径 (trials/{case_id}/trial_{index}) 和旧路径回退。
    """
    from app.services.ssh_skill_client import get_shared_client
    import yaml

    cfg_path = _V4_ROOT / "config" / "user_config.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))

    ssh_alias = cfg.get("server", {}).get("ssh_alias", "wrf-server")
    wrf_cfg = cfg.get("wrf", {})

    exe = get_shared_client(ssh_alias)
    wrf_home = wrf_cfg.get("home", "/home/zuofengtao/Project/20260506_WRFAuto_server")
    wrf_run_dir = wrf_cfg.get("wrf_run_dir", "WRF/test/em_real")

    # 设置环境变量 (ncdump 需要 netcdf lib + bin)
    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    nc_bin = f"{wrf_home}/LIBRARIES/netcdf/bin"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={nc_bin}:{mp_bin}:$PATH && "

    # 先试新路径 (trials/{case_id}/trial_{index})，回退旧路径
    trial_dir_new = f"{wrf_home}/{wrf_run_dir}/trials/{case_id}/trial_{trial_index:03d}" if case_id else ""
    trial_dir_old = f"{wrf_home}/{wrf_run_dir}/trial_{trial_index:03d}"
    if trial_dir_new:
        ec, out, _ = exe.execute(f"test -d {trial_dir_new} && echo OK || echo MISSING")
        trial_dir = trial_dir_new if "OK" in out else trial_dir_old
    else:
        trial_dir = trial_dir_old

    check_dir = {
        "trial_dir": trial_dir,
        "log_dir": f"{wrf_home}/{wrf_run_dir}",
    }

    return exe, check_dir


def _connect_palm(trial_index: int):
    """PALM 验证用 SSH 连接 + 路径解析。

    Returns:
        (executor, check_dir)
    """
    from app.functions.provider_palm import _connect as _ssh_connect
    from app.functions.validation.configs import _palm_path_resolver

    exe, env = _ssh_connect()
    check_dir = _palm_path_resolver(env, trial_index)

    return exe, check_dir


# ── 工具列表导出 ─────────────────────────────────────────────────────

VALIDATION_TOOLS = [
    _handle_validate_output,
]
