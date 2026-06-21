"""任务分解规划器。

AI 收到用户需求后，首步调用 decompose_task 将任务分解为有序步骤列表。
然后按步骤逐个执行，每完成一步调用 update_step_status 更新状态。
"""

from __future__ import annotations

import json
from datetime import datetime

from agno.tools import tool
from agent.planning.validators import validate_plan_steps
from agent.output import log_tool, plan as _output_plan, detail as _output_detail

# ── 模块级规划状态（工具间共享，同进程持久化） ─────────────────────────
_PLAN_STATE: dict[str, dict] = {}

# ── 雷达检测标记（_detect_plan_type 设置，_handle_decompose_task 读取）───
_RADAR_DETECTED: bool = False

# ── WRF 工作流模板 ──────────────────────────────────────────────────────

FULL_SIMULATION_STEPS = [
    {"step": 1,  "name": "check_remote_env",   "description": "预检远程环境（ERA5 数据、VTable、可执行文件、磁盘空间）"},
    {"step": 2,  "name": "query_knowledge",     "description": "查询知识库，确定合适的物理方案和关键参数"},
    {"step": 3,  "name": "generate_namelist",   "description": "生成 namelist.input 和 namelist.wps 配置文件"},
    {"step": 4,  "name": "validate_namelist_config", "description": "程序化校验 namelist 配置的所有硬性约束"},
    {"step": 5,  "name": "run_wrf",             "description": "执行 WPS + WRF 模拟"},
    {"step": 6,  "name": "download_trial",      "description": "将远程 trial 目录下载到本地"},
    {"step": 7,  "name": "extract_metrics",     "description": "提取所有域的温度、风速、压力等指标"},
    {"step": 8,  "name": "check_guard",         "description": "护栏检查：NaN、CFL 不稳定性、物理范围越界"},
    {"step": 9,  "name": "check_requirement",   "description": "对照需求契约检查结果是否满足用户需求"},
    {"step": 10, "name": "generate_plots",      "description": "获取绘图建议（含提示词），AI 用 execute_python 执行绘制"},
]

RERUN_STEPS = [
    {"step": 1, "name": "diagnose_failure",     "description": "诊断上一次运行失败的原因"},
    {"step": 2, "name": "apply_changes",        "description": "修改参数修正问题"},
    {"step": 3, "name": "run_wrf",              "description": "重新执行 WRF 模拟"},
    {"step": 4, "name": "download_trial",       "description": "下载结果到本地"},
    {"step": 5, "name": "extract_metrics",      "description": "提取模拟指标"},
    {"step": 6, "name": "check_guard",          "description": "护栏检查"},
    {"step": 7, "name": "check_requirement",    "description": "需求契约检查"},
    {"step": 8, "name": "generate_plots",       "description": "生成图表"},
]

PALM_RERUN_STEPS = [
    {"step": 1,  "name": "diagnose_failure",     "description": "诊断上一次 PALM 运行失败的原因（diagnose_palm_log / diagnose_failure）"},
    {"step": 2,  "name": "generate_palm_namelist", "description": "重新生成 palm_p3d 配置修正问题"},
    {"step": 3,  "name": "run_palm",             "description": "重新执行 PALM 模拟"},
    {"step": 4,  "name": "check_palm_job",       "description": "轮询作业状态"},
    {"step": 5,  "name": "validate_output",      "description": "远端 L1 验证"},
    {"step": 6,  "name": "download_palm_trial",  "description": "下载结果到本地"},
    {"step": 7,  "name": "validate_output",      "description": "本地 L1 验证"},
    {"step": 8,  "name": "validate_output",      "description": "L2 物理验证"},
    {"step": 9,  "name": "validate_output",      "description": "L3 交叉验证"},
    {"step": 10, "name": "check_guard",           "description": "护栏检查"},
    {"step": 11, "name": "check_requirement",     "description": "需求契约检查"},
    {"step": 12, "name": "generate_plots",        "description": "生成图表"},
]

ANALYZE_STEPS = [
    {"step": 1, "name": "download_trial",       "description": "下载远程结果到本地"},
    {"step": 2, "name": "extract_metrics",      "description": "提取模拟指标"},
    {"step": 3, "name": "check_guard",          "description": "护栏检查"},
    {"step": 4, "name": "check_requirement",    "description": "需求契约检查"},
    {"step": 5, "name": "generate_plots",       "description": "生成图表"},
]

CHECK_ONLY_STEPS = [
    {"step": 1, "name": "check_remote_env",     "description": "预检远程环境"},
]

OPTIMIZE_STEPS = [
    {"step": 1,  "name": "check_remote_env",      "description": "预检远程环境（ERA5 数据、VTable、可执行文件、磁盘空间）"},
    {"step": 2,  "name": "query_knowledge",        "description": "查询知识库，确定初始物理方案和关键参数"},
    {"step": 3,  "name": "generate_namelist",      "description": "生成 namelist.input 和 namelist.wps 配置文件"},
    {"step": 4,  "name": "validate_namelist_config","description": "程序化校验 namelist 配置的所有硬性约束"},
    {"step": 5,  "name": "run_wrf",                "description": "执行 WPS + WRF 模拟"},
    {"step": 6,  "name": "download_trial",         "description": "将远程 trial 目录下载到本地"},
    {"step": 7,  "name": "extract_metrics",        "description": "提取所有域的温度、风速、压力等指标"},
    {"step": 8,  "name": "check_guard",            "description": "护栏检查：NaN、CFL 不稳定性、物理范围越界"},
    {"step": 9,  "name": "check_requirement",      "description": "对照优化目标检查结果是否满足要求"},
    {"step": 10, "name": "validate_output",        "description": "L2 物理合理性 + L3 交叉验证（stage=wrf, level=2/3）"},
    {"step": 11, "name": "execute_python",         "description": "用 Python 写代码做深度分析（如画时间序列对比、偏差时空分布、廓线分析），分析结果存入 trial_dir/analysis/"},
    {"step": 12, "name": "apply_changes",          "description": "基于深度分析结果，记录参数修改决策（改什么、为什么、置信度）"},
    {"step": 13, "name": "generate_namelist",      "description": "将修改后的参数写入 namelist.input（步数递增，继续下一轮迭代）"},
    {"step": 14, "name": "generate_plots",         "description": "获取绘图建议（含提示词），AI 用 execute_python 执行绘制"},
    {"step": 15, "name": "reflect_on_completion",  "description": "回顾整个优化过程"},
    {"step": 16, "name": "write_experience",       "description": "记录经验和最优参数配置"},
]

PALMPY_ONLY_STEPS = [
    {"step": 1, "name": "query_knowledge",      "description": "查询 knowledge/palm/palmpy_config.md 了解参数说明"},
    {"step": 2, "name": "generate_palmpy_config", "description": "生成 palmpy.ini 配置文件"},
    {"step": 3, "name": "run_palmpy",            "description": "在远程服务器执行 PALMPY 预处理"},
    {"step": 4, "name": "write_experience",      "description": "记录本次 PALMPY 运行中遇到的新问题和解决方案"},
]

PALM_FULL_SIMULATION_STEPS = [
    {"step": 1,  "name": "check_palm_env",       "description": "预检 PALM 环境"},
    {"step": 2,  "name": "generate_palm_namelist", "description": "生成 palm_p3d namelist"},
    {"step": 3,  "name": "run_palm",             "description": "远程执行 PALM 模拟"},
    {"step": 4,  "name": "check_palm_job",       "description": "轮询作业状态"},
    {"step": 5,  "name": "validate_output",      "description": "远端 L1 验证（文件/日志/ncdump）"},
    {"step": 6,  "name": "download_palm_trial",  "description": "下载结果到本地"},
    {"step": 7,  "name": "validate_output",      "description": "本地 L1 验证（变量/NaN/全零）"},
    {"step": 8,  "name": "inspect_palm_output",  "description": "检查关键变量"},
    {"step": 9,  "name": "validate_output",      "description": "L2 物理验证（剖面/通量/TKE）"},
    {"step": 10, "name": "validate_output",      "description": "L3 交叉验证（PALM vs WRF）"},
    {"step": 11, "name": "check_guard",           "description": "护栏检查（NaN/日志/变量物理范围）"},
    {"step": 12, "name": "check_requirement",     "description": "需求契约检查（时间间隔/变量）"},
    {"step": 13, "name": "generate_plots",        "description": "获取绘图建议（含 PALM 提示词）"},
    {"step": 14, "name": "execute_python",        "description": "执行绘图代码"},
    {"step": 15, "name": "reflect_on_completion", "description": "回顾"},
    {"step": 16, "name": "write_experience",      "description": "记录本次 PALM 运行中遇到的新问题和解决方案"},
]

# ── WRF+PALM 耦合模拟模板（含 WRF 验证门控） ──────────────────────────

WRF_PALM_COUPLED_STEPS = [
    # ── Phase 1: WRF setup and execution ──
    {"step": 1,  "name": "check_remote_env",       "description": "预检远程环境（ERA5 数据、VTable、可执行文件、磁盘空间）"},
    {"step": 2,  "name": "query_knowledge",         "description": "查询知识库，确定合适的物理方案和关键参数"},
    {"step": 3,  "name": "generate_namelist",       "description": "生成 namelist.input 和 namelist.wps 配置文件"},
    {"step": 4,  "name": "validate_namelist_config", "description": "程序化校验 namelist 配置的所有硬性约束"},
    {"step": 5,  "name": "run_wrf",                 "description": "执行 WPS + WRF 模拟"},
    {"step": 6,  "name": "check_wrf_job",           "description": "轮询 WRF 作业状态"},

    # ── Phase 2: WRF 验证门控（全部通过后才能进入 Phase 3 WRF4PALM） ──
    {"step": 7,  "name": "validate_output",         "description": "WRF L1 远端验证（文件/日志/ncdump/CFL），stage=wrf scope=remote"},
    {"step": 8,  "name": "download_trial",          "description": "将远程 trial 目录下载到本地"},
    {"step": 9,  "name": "extract_metrics",         "description": "提取所有域的温度、风速、压力等指标"},
    {"step": 10, "name": "check_guard",             "description": "WRF 护栏检查（NaN/CFL/物理范围越界）"},
    {"step": 11, "name": "validate_output",         "description": "WRF L2 物理验证（剖面/通量/TKE），level=2 stage=wrf"},
    {"step": 12, "name": "validate_output",         "description": "WRF L3 交叉验证 vs ERA5（表面场+风廓线），level=3 stage=wrf check_type=era5"},
    {"step": 13, "name": "check_requirement",       "description": "对照需求契约检查 WRF 结果是否满足用户需求"},

    # ── Phase 3: WRF4PALM 插值（gated by Phase 2 passing） ──
    {"step": 14, "name": "list_wrf_trials",         "description": "列出可用 WRF trial，让用户选择"},
    {"step": 15, "name": "prepare_wrf4palm_data",   "description": "复制 wrfout 到 WRF4PALM 目录"},
    {"step": 16, "name": "generate_wrf4palm_config", "description": "生成 wrf4palm.ini（wrf_output_path=./wrf_output/）"},
    {"step": 17, "name": "run_wrf4palm",            "description": "远程执行 WRF4PALM 插值"},

    # ── Phase 4: PALM setup and execution ──
    {"step": 18, "name": "check_palm_env",          "description": "预检 PALM 环境"},
    {"step": 19, "name": "generate_palm_namelist",  "description": "生成 palm_p3d namelist"},
    {"step": 20, "name": "run_palm",                "description": "远程执行 PALM 模拟"},
    {"step": 21, "name": "check_palm_job",          "description": "轮询 PALM 作业状态"},

    # ── Phase 5: PALM 验证 ──
    {"step": 22, "name": "validate_output",         "description": "PALM L1 远端验证（文件/日志/ncdump），stage=palm scope=remote"},
    {"step": 23, "name": "download_palm_trial",     "description": "下载 PALM 结果到本地"},
    {"step": 24, "name": "validate_output",         "description": "PALM L1 本地验证（变量/NaN/全零），stage=palm scope=local"},
    {"step": 25, "name": "inspect_palm_output",     "description": "检查 PALM 关键变量"},
    {"step": 26, "name": "validate_output",         "description": "PALM L2 物理验证（剖面/通量/TKE），level=2 stage=palm"},
    {"step": 27, "name": "validate_output",         "description": "PALM L3 交叉验证（PALM vs WRF），level=3 stage=palm check_type=palm_vs_wrf"},
    {"step": 28, "name": "check_guard",             "description": "PALM 护栏检查（NaN/日志/变量物理范围）stage=palm"},
    {"step": 29, "name": "check_requirement",       "description": "PALM 需求检查（输出时间间隔/变量）stage=palm"},

    # ── Phase 6: 报告 ──
    {"step": 30, "name": "generate_plots",          "description": "获取绘图建议（含提示词）"},
    {"step": 31, "name": "execute_python",          "description": "执行绘图代码"},
    {"step": 32, "name": "reflect_on_completion",   "description": "回顾"},
    {"step": 33, "name": "write_experience",        "description": "记录经验"},
]

# ── 雷达步骤注入 ────────────────────────────────────────────────────────

_RADAR_STEPS = [
    {"name": "register_radar_source",
     "description": "注册 CDWL 激光雷达数据源，指定 CSV 目录和站址信息"},
    {"name": "convert_radar_to_obs",
     "description": "将 CDWL 雷达 CSV 转换为风廓线文件，output_dir 必须设为当前 config_dir/radar_obs；run_wrf 会在 WPS 后利用 met_em 自动生成 OBS_DOMAIN"},
]


def _inject_radar_steps(steps: list[dict]) -> list[dict]:
    """将雷达步骤注入 wrf_palm 模板。

    在 generate_namelist 之后插入，使转换工具可以把输出写入当前 config_dir。
    """
    # 找到 generate_namelist 的位置
    insert_after = -1
    for i, s in enumerate(steps):
        if s["name"] == "generate_namelist":
            insert_after = i
            break

    if insert_after < 0:
        # 找不到插入点，直接追加到开头后
        insert_after = 0

    new_steps = []
    for i, s in enumerate(steps):
        new_steps.append(s)
        if i == insert_after:
            for rs in _RADAR_STEPS:
                new_steps.append(dict(rs, status="pending"))
            # clear the rest will be renumbered

    # 重新编号
    for idx, s in enumerate(new_steps):
        s["step"] = idx + 1

    return new_steps


_PLAN_TEMPLATES = {
    "full":    FULL_SIMULATION_STEPS,
    "rerun":   RERUN_STEPS,
    "optimize": OPTIMIZE_STEPS,
    "analyze": ANALYZE_STEPS,
    "check":   CHECK_ONLY_STEPS,
    "palmpy":  PALMPY_ONLY_STEPS,
    "palm":    PALM_FULL_SIMULATION_STEPS,
    "palm_rerun": PALM_RERUN_STEPS,
    "wrf_palm": WRF_PALM_COUPLED_STEPS,
}


def _detect_plan_type(description: str) -> str:
    """通过关键词匹配自动检测最适合的计划类型。"""
    global _RADAR_DETECTED
    desc_lower = description.lower()
    # 雷达关键词检测（设置标记供后续步骤注入使用）
    _RADAR_DETECTED = any(kw in desc_lower for kw in ["雷达", "cdwl", "lidar", "激光雷达"])

    # PALMPY 预处理（放 WRF 关键词前，避免 palmpy 被误匹配为 WRF）
    if any(kw in desc_lower for kw in ["palmpy", "palmpy 预处理", "静态数据生成", "make_static"]):
        return "palmpy"
    # 检查/预检
    if any(kw in desc_lower for kw in ["检查环境", "预检", "环境检查", "check_env"]):
        return "check"
    # 重跑/修复（优先级高于分析）
    if any(kw in desc_lower for kw in ["重跑", "重新", "修复", "修正", "retry", "rerun", "fix"]):
        # PALM 重跑
        if any(kw in desc_lower for kw in ["palm", "大涡模拟"]):
            return "palm_rerun"
        return "rerun"
    # Q-Loop 质量闭环/参数优化
    if any(kw in desc_lower for kw in ["诊断", "调参", "优化", "效果不好", "质量闭环", "qloop", "q-loop"]):
        # PALM 优化 → palm_rerun
        if any(kw in desc_lower for kw in ["palm", "大涡模拟"]):
            return "palm_rerun"
        # WRF 参数优化 → optimize 模板（含深度分析 + 迭代循环引导）
        if any(kw in desc_lower for kw in ["优化", "调参"]):
            return "optimize"
        return "rerun"
    # 仅分析已有结果
    if any(kw in desc_lower for kw in ["分析", "查看结果", "查看图表", "图表", "画图"]):
        return "analyze"
    # PALM 大涡模拟 → 使用 WRF+PALM 耦合模板（含 WRF 验证门控）
    if any(kw in desc_lower for kw in ["palm 大涡模拟", "palm 模拟", "palm_simulation", "大涡模拟"]):
        return "wrf_palm"
    # 检查环境（单独关键词需要放在其他规则之后，避免误匹配）
    if any(kw in desc_lower for kw in ["检查", "check"]):
        return "check"
    # 默认为完整模拟
    return "full"


# ── 工具 1. 分解任务 ────────────────────────────────────────────────────

DECOMPOSE_TASK_SCHEMA = {
    "type": "object",
    "properties": {
        "description": {
            "type": "string",
            "description": "用户请求的完整描述",
        },
        "plan_type": {
            "type": "string",
            "enum": ["auto", "full", "rerun", "optimize", "analyze", "check", "palm", "palm_rerun", "wrf_palm"],
            "description": "计划类型：auto 自动检测，full 完整模拟，rerun 修正重跑，optimize 多轮参数优化迭代（含深度分析），analyze 仅分析已有结果，check 仅检查环境，palm PALM 模拟（已有 WRF 数据），palm_rerun PALM 重跑，wrf_palm WRF+PALM 耦合模拟（含 WRF 验证门控）",
        },
        "steps": {
            "type": "string",
            "description": "自定义步骤列表（JSON 数组字符串，每个元素有 name 和 description）。"
                         "如果提供此参数，将直接使用自定义步骤覆盖模板。"
                         "格式: [{\"name\": \"工具名\", \"description\": \"步骤说明\"}, ...]",
        },
        "max_retries": {
            "type": "integer",
            "description": "Q-Loop 质量闭环的最大重试次数（默认 3，超过后标记人工介入）",
        },
    },
    "required": ["description"],
}


@tool(name="decompose_task", show_result=True)
@log_tool("分解任务")
def _handle_decompose_task(
    description: str,
    plan_type: str = "auto",
    steps: str = "",
    max_retries: int = 3,
) -> str:
    """将用户的需求分解为有序的步骤列表。必须在开始任何复杂任务前首先调用此工具。

    使用场景：
    - 用户提出 WRF 模拟需求时，首先调用此工具分解任务
    - 需要重新运行时，也先调用此工具获取新的步骤列表
    - 仅分析已有结果时，通过 plan_type="analyze" 生成分析步骤

    自定义步骤：
    在调用此工具前，你应该先在回复中输出你的规划思路（步骤列表、每步预期结果、
    前置条件和备选方案），然后将规划作为 steps 参数传入。这样 decompose_task
    会记录你的定制计划而不是通用模板。

    如果你不提供 steps，系统会根据 plan_type 自动选择模板。
    """

    # ── 1. 确定步骤列表 ────────────────────────────────────────────
    if steps:
        # 使用 LLM 自定义步骤
        try:
            custom_steps = json.loads(steps)
        except json.JSONDecodeError:
            return json.dumps({
                "status": "error",
                "error": f"steps 不是有效的 JSON 数组: {steps[:100]}",
            }, ensure_ascii=False)
        if not isinstance(custom_steps, list) or not custom_steps:
            return json.dumps({
                "status": "error",
                "error": "steps 必须是包含至少一个元素的 JSON 数组",
            }, ensure_ascii=False)

        validated = []
        for i, s in enumerate(custom_steps):
            name = s.get("name", "").strip()
            if not name:
                return json.dumps({
                    "status": "error",
                    "error": f"步骤 {i+1} 缺少 name 字段",
                }, ensure_ascii=False)
            validated.append({
                "step": i + 1,
                "name": name,
                "description": s.get("description", "").strip(),
                "status": "pending",
            })
        steps_list = validated
        plan_type = "custom"
        _source = "LLM 自定义规划"

        # ── 1.5 三层校验 ─────────────────────────────────────
        _vr = validate_plan_steps(steps_list)
        if not _vr["valid"]:
            return json.dumps({
                "status": "error",
                "error": "步骤规划校验未通过，请根据以下错误修正后重试",
                "validation_errors": _vr["errors"],
                "validation_warnings": _vr.get("warnings", []),
            }, ensure_ascii=False)
    else:
        # 关键词匹配 → 模板
        if plan_type == "auto":
            plan_type = _detect_plan_type(description)
        steps_list = _PLAN_TEMPLATES.get(plan_type, FULL_SIMULATION_STEPS)
        steps_list = [dict(s, status="pending") for s in steps_list]
        _source = f"模板 ({plan_type})"

        # 雷达步骤注入（仅 wrf_palm 耦合模板）
        if _RADAR_DETECTED and plan_type == "wrf_palm":
            steps_list = _inject_radar_steps(steps_list)
            _source += "+雷达"

    # ── 2. 生成计划 ID ─────────────────────────────────────────────
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    plan_id = f"plan_{ts}_{len(_PLAN_STATE) + 1}"

    # ── 3. 保存到状态 ─────────────────────────────────────────────
    _PLAN_STATE[plan_id] = {
        "plan_id": plan_id,
        "description": description,
        "plan_type": plan_type,
        "steps": steps_list,
        "total_steps": len(steps_list),
        "completed_steps": 0,
        "failed_steps": 0,
        "created_at": ts,
        "status": "in_progress",
        "qloop": {
            "retry_count": 0,
            "max_retries": max_retries,
            "history": [],
            "escalated": False,
        },
    }
    if plan_type != "custom":
        _PLAN_STATE[plan_id]["template_fallback"] = True

    summary = {
        "plan_id": plan_id,
        "plan_type": plan_type,
        "total_steps": len(steps_list),
        "steps": steps_list,
        "summary": f"计划已创建：共 {len(steps_list)} 步（{_source}），"
                   f"请按编号顺序执行，每完成一步调用 update_step_status 更新状态",
    }

    _output_plan(f"计划 {plan_id} 已创建，共 {len(steps_list)} 步（{_source}）")
    for _s in steps_list:
        _output_detail(f"步骤{_s['step']}: {_s['name']} — {_s['description']}")
    return json.dumps(summary, ensure_ascii=False, indent=2)


PLANNER_TOOLS = [
    _handle_decompose_task,
]
