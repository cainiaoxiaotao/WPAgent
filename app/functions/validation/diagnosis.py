"""诊断引擎 — 验证失败时提供修复建议。

双源设计:
  1. 规则诊断: 已知检查项的固定修复建议 (rule, confidence=high)
  2. 经验诊断: 从经验仓库 query 匹配的修复方案 (experience, confidence=medium)

进化:
  - 规则命中不到的问题 → report 返回 fix=null
  - AI 分析修复后调 write_experience → 下次命中经验
  - 经验命中 count>=3 可升级为规则 (人工审查)
"""

from pathlib import Path
import json as _json

_V4_ROOT = Path(__file__).resolve().parent.parent.parent.parent


# ── 规则诊断映射 ───────────────────────────────────────────────────────────
# key = f"{stage}:{check_name}:{partial_message_match}"

_FIX_RULES = [
    # ── WRF ──
    {
        "match": "wrf:files_exist:MISSING",
        "label": "WRF 输出文件缺失",
        "fix": {
            "tool": "diagnose_rsl_log",
            "params": {},
            "reason": "WRF trial 目录无 wrfout 文件，模拟可能未正确执行。请先诊断 rsl 日志了解失败原因，修复后重新运行 WRF。",
            "confidence": "high",
        },
    },
    {
        "match": "wrf:wrf_log_signal:fatal_errors",
        "label": "WRF 致命错误",
        "fix": {
            "tool": "diagnose_rsl_log",
            "params": {},
            "reason": "rsl.error 中发现致命错误。请先诊断日志，根据诊断结果修复 namelist 参数后重新运行。",
            "confidence": "high",
        },
    },
    {
        "match": "wrf:wrf_log_signal:CFL",
        "label": "WRF CFL 不稳定",
        "fix": {
            "tool": "apply_changes",
            "params": {
                "changes": [
                    {"parameter": "time_step", "new_value": None}  # AI 填具体值
                ]
            },
            "reason": "CFL 警告过多。建议将 time_step 减小 (6×dx_km, 如 27km→162s, 9km→54s, 3km→18s)。",
            "confidence": "high",
        },
    },
    {
        "match": "wrf:wrf_log_signal:NaN",
        "label": "WRF NaN 输出",
        "fix": {
            "tool": "diagnose_rsl_log",
            "params": {},
            "reason": "rsl.error 中发现 NaN 值。请先诊断日志，常见原因为 CFL 不稳定或输入数据问题。",
            "confidence": "high",
        },
    },
    {
        "match": "wrf:netcdf_structure:ncdump 失败",
        "label": "WRF NetCDF 文件损坏",
        "fix": {
            "tool": "apply_changes",
            "params": {},
            "reason": "wrfout 文件无法被 ncdump 读取，可能文件损坏。建议检查磁盘空间和 io_form 参数 (应为 2, netCDF classic)。",
            "confidence": "high",
        },
    },
    {
        "match": "wrf:netcdf_dims_stable:维度不一致",
        "label": "WRF 首尾文件维度不一致",
        "fix": {
            "tool": "diagnose_rsl_log",
            "params": {},
            "reason": "wrfout 各 time step 的维度不同，模拟中途可能出错重启过。建议诊断 rsl 日志确认。",
            "confidence": "high",
        },
    },

    # ── PALM ──
    {
        "match": "palm:files_exist:MISSING",
        "label": "PALM 输出文件缺失",
        "fix": {
            "tool": "run_palm",
            "params": {},
            "reason": "PALM SoftwareRun 的 OUTPUT 目录无 .nc 文件。请检查 MONITORING 下的 palmrun 和 RUN_CONTROL 日志。常见原因包括 namelist、driver、磁盘或 MPI 配置问题。",
            "confidence": "high",
        },
    },
    {
        "match": "palm:file_count_min:",
        "label": "PALM 输出文件数不足",
        "fix": {
            "tool": "check_palm_job",
            "params": {},
            "reason": ".nc 文件数少于预期。模拟可能未完全结束，请检查作业状态。如果已完成但文件数少，可能是 end_time 或 output_dt 设置问题。",
            "confidence": "medium",
        },
    },
    {
        "match": "palm:palm_log_signal:确定性崩溃信号",
        "label": "PALM 日志确认崩溃",
        "fix": {
            "tool": "check_palm_job",
            "params": {},
            "reason": "MONITORING 日志中发现确定性崩溃信号。请加载 recovery-management，并用 diagnose_palm_log 读取当前 SoftwareRun 日志。",
            "confidence": "high",
        },
    },
    {
        "match": "palm:netcdf_structure:ncdump 失败",
        "label": "PALM NetCDF 文件损坏",
        "fix": {
            "tool": "run_palm",
            "params": {},
            "reason": ".nc 文件无法被 ncdump 读取。可能是写入未完成或文件损坏，建议检查当前 SoftwareRun 的 MONITORING 日志后再决定是否重试。",
            "confidence": "high",
        },
    },
    {
        "match": "palm:local:no_nan",
        "label": "PALM 输出含 NaN/Inf",
        "fix": {
            "tool": "check_palm_job",
            "params": {"diagnose": True},
            "reason": "PALM 输出文件中发现 NaN/Inf 值。这通常由 LES 数值不稳定导致，建议检查 RUN_CONTROL 中的 CFL 信息和模拟参数。",
            "confidence": "medium",
        },
    },
    {
        "match": "palm:local:vars_present",
        "label": "PALM 变量缺失",
        "fix": {
            "tool": "generate_palm_namelist",
            "params": {},
            "reason": "PALM 输出缺失关键变量。请检查 namelist 中 data_output 和 data_output_pr 是否包含了所需的变量。",
            "confidence": "medium",
        },
    },
]


def diagnose(stage: str, check_results: list[dict]) -> list[dict]:
    """根据检查结果生成诊断和修复建议。

    Args:
        stage: 阶段名
        check_results: [{check_name, passed, message, details}, ...]

    Returns:
        [{check_name, passed, message, diagnosis, fix}, ...]
        每个失败的检查项附加 diagnosis 和 fix (如有规则匹配)
    """
    enriched = []
    for r in check_results:
        entry = dict(r)
        if not r.get("passed", True):
            # 尝试匹配规则
            fix = _match_rule(stage, r["check_name"], r.get("message", ""))
            if fix:
                entry["diagnosis"] = fix["reason"]
                entry["fix"] = fix
            else:
                entry["diagnosis"] = "无已知修复规则，请 AI 分析后手动修复并记录经验"
                entry["fix"] = None
        enriched.append(entry)
    return enriched


def _match_rule(stage: str, check_name: str, message: str) -> dict | None:
    """规则匹配 — 按 阶段+检查项+消息特征 匹配修复建议。"""
    for rule in _FIX_RULES:
        parts = rule["match"].split(":", 2)
        if len(parts) < 2:
            continue
        rule_stage = parts[0]
        rule_check = parts[1]
        rule_msg = parts[2] if len(parts) > 2 else ""

        if rule_stage == stage and rule_check == check_name:
            if rule_msg and rule_msg not in message:
                continue
            return dict(rule["fix"])

    # 尝试查询经验库
    return _query_experience(stage, check_name, message)


def _query_experience(stage: str, check_name: str, message: str) -> dict | None:
    """查询经验库 — 从 experience/ 目录中搜索匹配的修复经验。

    经验文件名格式: YYYYMMDD_描述.md
    内部包含 tags 和 fix 块。
    """
    exp_dir = _V4_ROOT / "knowledge" / "experience"
    if not exp_dir.exists():
        return None

    # 搜索关键词
    keywords = [stage, check_name]
    if "NaN" in message or "nan" in message:
        keywords.append("NaN")
    if "CFL" in message:
        keywords.append("CFL")

    # 遍历经验文件, 找包含匹配关键词的
    for f in sorted(exp_dir.iterdir(), reverse=True):
        if f.suffix != ".md":
            continue
        try:
            content = f.read_text(encoding="utf-8")
        except Exception:
            continue

        # 匹配关键词数 >= 2 才算相关
        matched = sum(1 for k in keywords if k.lower() in content.lower())
        if matched >= 2:
            # 尝试提取 fix 信息
            import re
            fix_match = re.search(r'修复.*?[:：]\s*(.+?)(?:\n\n|\Z)', content, re.DOTALL)
            if fix_match:
                return {
                    "tool": "ssh_execute",
                    "params": {},
                    "reason": f"经验文件 '{f.stem}' 提供了修复线索: {fix_match.group(1)[:200]}",
                    "confidence": "low",
                }

    return None
