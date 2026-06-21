"""报告构建器 — 将验证结果格式化为统一报告。

报告双面性:
  - 人类消费: passed / failed, 简短描述
  - AI 消费: 结构化数据, diagnosis + fix 供工具链自动处理
"""

import json as _json


def build_report(
    stage: str,
    scope: str,
    trial_index: int,
    check_results: list[dict],
    overall_passed: bool,
    extra: dict | None = None,
    level: int = 1,
) -> str:
    """构建验证报告 JSON。

    Args:
        stage: 阶段名
        scope: "remote" | "local"
        trial_index: trial 编号
        check_results: enchanced 检查结果 (含 diagnosis, fix)
        overall_passed: 整体是否通过
        extra: 额外信息 (如文件路径、模拟参数等)
        level: 验证等级 (1=数据完整性, 2=物理合理性)

    Returns:
        JSON string 格式的报告
    """
    failed = [r for r in check_results if not r.get("passed", True)]

    # 构建人类可读摘要
    passed_count = sum(1 for r in check_results if r.get("passed", True))
    total_count = len(check_results)

    if level == 2:
        # L2 使用 plausibility 三元判定
        plausible = sum(1 for r in check_results if r.get("plausibility") == "plausible")
        questionable = sum(1 for r in check_results if r.get("plausibility") == "questionable")
        implausible = sum(1 for r in check_results if r.get("plausibility") == "implausible")

        if overall_passed and implausible == 0 and questionable == 0:
            summary = f"[PASS] L2 物理验证通过: {plausible}/{total_count} plausible"
        elif overall_passed:
            summary = (f"[PASS] L2 物理验证: {plausible} plausible, {questionable} questionable"
                       f" (有 warning, 不阻断)")
        else:
            fail_msgs = [f"{f['check_name']}: {f.get('message', '')}" for f in failed[:5]]
            summary = (f"[FAIL] L2 物理验证: {plausible} plausible, {questionable} questionable, "
                       f"{implausible} implausible\n  - " + "\n  - ".join(fail_msgs))
    elif level == 3:
        plausible = sum(1 for r in check_results if r.get("plausibility") == "plausible")
        questionable = sum(1 for r in check_results if r.get("plausibility") == "questionable")
        implausible = sum(1 for r in check_results if r.get("plausibility") == "implausible")

        if overall_passed and implausible == 0 and questionable == 0:
            summary = f"[PASS] L3 交叉验证通过: {plausible}/{total_count} plausible"
        elif overall_passed:
            summary = (f"[PASS] L3 交叉验证: {plausible} plausible, {questionable} questionable"
                       f" (有 warning, 不阻断)")
        else:
            fail_msgs = [f"{f['check_name']}: {f.get('message', '')}" for f in failed[:5]]
            summary = (f"[FAIL] L3 交叉验证: {plausible} plausible, {questionable} questionable, "
                       f"{implausible} implausible\n  - " + "\n  - ".join(fail_msgs))
    else:
        if overall_passed:
            summary = f"[PASS] L1 验证通过: {passed_count}/{total_count} 检查项通过"
        elif failed:
            fail_msgs = [f"{f['check_name']}: {f.get('message', '')}" for f in failed[:5]]
            summary = (f"[FAIL] L1 验证不通过: {passed_count}/{total_count} 通过, "
                       f"{len(failed)} 项失败\n  - " + "\n  - ".join(fail_msgs))
        else:
            summary = f"[WARN] L1 验证: {passed_count}/{total_count} 通过"

    # 构建诊断 + 修复建议 (供 AI 消费)
    all_fixes = []
    for r in check_results:
        if not r.get("passed", True) and r.get("fix"):
            all_fixes.append({
                "check_name": r["check_name"],
                "diagnosis": r.get("diagnosis", ""),
                **r["fix"],
            })

    report = {
        "status": "ok" if overall_passed else "failed",
        # ── 元信息 ──
        "level": level,
        "stage": stage,
        "scope": scope,
        "trial_index": trial_index,
        # ── 汇总 ──
        "summary": summary,
        "passed": overall_passed,
        "all_checks_passed": overall_passed,
        "stats": {
            "total": total_count,
            "passed": passed_count,
            "failed": len(failed),
        },
        # ── 消费层 1: 人类快速浏览 ──
        "checks": check_results,
        # ── 消费层 2: AI 自动处理 ──
        "diagnosis": {
            "conclusion": "全部通过" if overall_passed else f"验证失败: {len(failed)} 项未通过",
            "failed_checks": len(failed),
            "suggested_fixes": all_fixes if all_fixes else None,
            "needs_human": False,
        },
    }

    # L2/L3 附加 plausibility 统计
    if level in (2, 3):
        plausible = sum(1 for r in check_results if r.get("plausibility") == "plausible")
        questionable = sum(1 for r in check_results if r.get("plausibility") == "questionable")
        implausible = sum(1 for r in check_results if r.get("plausibility") == "implausible")
        report["plausibility"] = {
            "plausible": plausible,
            "questionable": questionable,
            "implausible": implausible,
        }
        report["diagnosis"]["conclusion"] = _l2_conclusion(plausible, questionable, implausible)

        # L3 附加 metrics 汇总
        if level == 3:
            all_metrics = {}
            for r in check_results:
                if r.get("metrics"):
                    all_metrics.update(r["metrics"])
            if all_metrics:
                report["metrics_summary"] = all_metrics

    if extra:
        report["extra"] = extra

    # 如果没有可用的修复方案, 标记 needs_human
    if failed and not all_fixes:
        report["diagnosis"]["needs_human"] = True
        report["diagnosis"]["suggested_fixes"] = None

    return _json.dumps(report, ensure_ascii=False, indent=2)


def _l2_conclusion(plausible: int, questionable: int, implausible: int) -> str:
    """L2 诊断结论。"""
    if implausible == 0 and questionable == 0:
        return f"全部通过 ({plausible}/{plausible} plausible)"
    if implausible == 0:
        return f"通过但有 {questionable} 项 warning"
    return f"不通过: {implausible} 项 implausible, {questionable} 项 questionable, {plausible} 项 plausible"
