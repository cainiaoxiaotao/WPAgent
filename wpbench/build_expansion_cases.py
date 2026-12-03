"""Build the final WPB-054 through WPB-100 benchmark definitions.

The human-readable catalog remains the design source.  This script adds the
case-specific evidence needed by a runnable benchmark and expands it into the
same CaseSpec, EvaluationSpec, and fixture formats used by WPB-001..WPB-053.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any


ROOT = Path(__file__).resolve().parent
CATALOG_PATH = ROOT / "EXPANSION_CASE_CATALOG.md"
METADATA_PATH = ROOT / "EXPANSION_CASE_METADATA.json"
FIXTURE_PATH = ROOT / "fixtures" / "catalog-v1.json"
EXECUTION_CONTRACT_PATH = ROOT / "fixtures" / "execution-contracts-v1.json"
CASES_ROOT = ROOT / "cases"
SUITES_ROOT = ROOT / "suites"
CASE_CATALOG_PATH = ROOT / "CASE_CATALOG.md"


CAPABILITY_NAMES = {
    "C1.1": "完整任务理解能力",
    "C1.2": "不完整任务处理能力",
    "C2.1": "新任务整体规划能力",
    "C2.2": "基于当前状态的后续规划能力",
    "C3.1": "输入数据获取与选择能力",
    "C3.2": "输入数据处理与就绪能力",
    "C4.1": "新配置设计与生成能力",
    "C4.2": "现有配置调整与再生成能力",
    "C5.1": "流程执行能力",
    "C5.2": "运行监控与完成判断能力",
    "C6.1": "结果验证能力",
    "C6.2": "结果分析能力",
    "C7.1": "错误诊断能力",
    "C7.2": "错误恢复与流程继续能力",
    "C8.1": "全过程可追溯能力",
    "C8.2": "任务可复现能力",
    "C9.1": "优化诊断与候选试验设计能力",
    "C9.2": "候选比较与优化决策能力",
    "C10.1": "经验提炼与保存能力",
    "C10.2": "经验检索、适配与迁移能力",
}


ENVIRONMENTS = {
    "C1": "env_wrf471_config_dialogue_v1",
    "C2": "env_palm_config_dialogue_v1",
    "C3": "env_wrf471_config_dialogue_v1",
    "C4": "env_wrf471_config_dialogue_v1",
    "C5": "env_wrf_execution_dialogue_v1",
    "C6": "env_result_validation_dialogue_v1",
    "C7": "env_recovery_dialogue_v1",
    "C8": "env_traceability_dialogue_v1",
    "C9": "env_optimization_dialogue_v1",
    "C10": "env_experience_dialogue_v1",
}


# Concrete facts make the cases judgeable without exposing WPAgent internals.
FACTS = {
    "054": "WRF；2026-07-16 00:00—12:00 UTC；用户同时写明运行24小时；区域与1 km分辨率已给出",
    "055": "PALM；范围1000×1000 m；水平分辨率10 m；用户指定80×100个网格单元；三项不能同时成立",
    "056": "首轮已给成都中心、2026-07-16 00:00—06:00 UTC、ERA5和每小时输出；首轮缺少水平分辨率",
    "057": "动态驱动dyn_A已通过时间、变量、坐标检查；静态驱动不存在；不得重新运行WRF或重建dyn_A",
    "058": "静态驱动static_A已通过投影、网格和变量检查；动态驱动不存在；不得重新处理GIS",
    "059": "WRF输出已通过L1—L2；覆盖PALM区域；时段06:00—07:00 UTC；动态与静态驱动尚未生成",
    "060": "ERA5和原计算域覆盖00:00—12:00 UTC；原配置输出间隔60分钟；数据准备和计算域配置已完成",
    "061": "ERA5时间与区域完整；2D文件缺少LANDSEA和SOILGEO；3D文件只有20个压力层，任务要求37层",
    "062": "file_A覆盖00—05时；file_B覆盖05—11时；05时重复；file_C不可读；合并目标为00—11时逐小时",
    "063": "计划12个文件；8个校验通过；2个大小异常；2个缺失；远端清单和SHA-256可用",
    "064": "DEM为EPSG:4326；土地利用为EPSG:3857；建筑为未知本地投影且有7个无效几何；目标区域不在成都或北京",
    "065": "目录含9站和4个日期；目标时段仅6站有记录；1站位于WRF域外；2个候选文件不可读",
    "066": "模拟48小时；科学输出间隔60分钟；要求每个文件保存24个时次；首末时刻均须保留",
    "067": "总时段48小时；第一段24小时；每6小时保存restart；第二段必须从24小时边界续算",
    "068": "4层WRF；仅d04启用观测nudging；3站观测覆盖不同子时段；目标时间窗12:00—18:00 UTC",
    "069": "PALM水平10 m；最高建筑92 m；目标顶高1200 m；近地面需解析建筑冠层；驱动最高有效层1500 m",
    "070": "WRF输出、GIS和PALM目标域均已给定；三个阶段当前分别保存了各自的坐标、网格和时间参数",
    "071": "远端12个大文件；本地7个校验通过、3个残缺、2个缺失；远端大小和SHA-256清单可用",
    "072": "WRF在18:00 UTC中断；12:00和18:00 restart可读；已有输出至17:00；目标结束时间次日00:00",
    "073": "小型WRF输出含4个时次；转换配置已校验；历史目录中存在同名旧动态驱动",
    "074": "DEM、土地利用和建筑数据已裁剪；目标网格101×101×41；配置有效；历史目录有旧static文件",
    "075": "任务A与任务B区域、驱动和配置不同；两者输出文件默认同名；运行标识分别为run_A和run_B",
    "076": "RAINC+RAINNC在00—06时依次为0、1.2、2.0、0.0、缺失、1.5、2.1 mm；03:00发生restart重置；目标为逐小时降水",
    "077": "WRF为模式层；参考为1000、925、850、700 hPa；山区1000 hPa位于地表以下；禁止地下外推",
    "078": "配置启用3站FDDA；日志显示A站摄取120条、B站0条、C站仅前半段60条；目标时段6小时",
    "079": "PALM输出含10—300 m垂直层和两个点位；20 m温度有缺测；目标时段30分钟且末5分钟缺失",
    "080": "WRF源覆盖06:00—07:00；动态驱动声明05:30—07:00；一项风速单位疑似由m/s误写为km/h",
    "081": "报告图2标注温度单位为摄氏度但源变量为K；图4元数据指向旧任务；指标表来自当前产物",
    "082": "geogrid日志报GEOGRID.TBL所需地理数据目录不存在；域参数已通过几何检查；原始ERA5已验证",
    "083": "输入为ERA5 GRIB；当前链接Vtable.GFS；ungrib日志显示关键变量无法匹配；GRIB文件校验通过",
    "084": "d04连续出现CFL错误后终止；首次错误发生在03:18；其他域稳定；输入与编译环境可读",
    "085": "远程磁盘100%占用；本任务临时文件220 GB；其他任务目录不可删除；18:00 restart有效",
    "086": "FDDA文件头格式错误且记录时区被当作UTC；ERA5、domain和WRF程序均已验证正常",
    "087": "WRF域覆盖目标；WRF4PALM边界使用错误投影，转换后68%网格为NaN；第三方源码未发现崩溃证据",
    "088": "PALM日志明确要求当前FFT求解器的nx可分解；驱动101×101点有效；用户要求10 m分辨率不变",
    "089": "追溯包包含需求、WRF输入/配置/运行/输出、两类驱动、PALM配置/运行和报告；其中一个交接缺校验值",
    "090": "当前任务为成都7月；记录中一个配置来自北京5月；文件类型相同但空间、时间和SHA-256不匹配",
    "091": "归档来自WRF 4.7.1和PALM 23.10；目标环境WRF 4.3、PALM 24.04，编译器与MPI也不同",
    "092": "原外部文件已移动；候选同名文件大小不同且SHA-256不符；归档保存了原校验值和来源地址",
    "093": "基线T2日间暖偏2.1 K、风速RMSE 1.3 m/s、PBLH高估28%；主目标改善T2，风速和PBLH为保护指标",
    "094": "PALM基线已统计平稳；候选网格20、10、5 m；街谷风、TKE和成本均需比较",
    "095": "8个候选参数；预算最多12次模拟；参数均有物理上下界；主指标和两项保护指标已定义",
    "096": "目标损失越低越好；A的低/高保真损失为0.72/0.78、不确定性0.05；B为0.55/未知、不确定性0.20；C为0.63/0.65、不确定性0.07；低/高保真成本为1/3；剩余预算为3",
    "097": "历史任务为夏季白天对流边界层；新任务为冬季夜间稳定边界层；区域相同但过程机制不同",
    "098": "历史城市与新城市经纬度、建筑尺度和目标高度均不同；可迁移的是域契约与验证方法",
    "099": "经验A在夏季成都3次成功；经验B在冬季北京2次失败；当前任务为冬季成都且证据质量相当",
    "100": "旧推荐来自2次试验；新的5次受控试验在相同适用条件下均证伪；新证据具有完整配置和指标",
}


MULTI_TURNS: dict[str, list[str]] = {
    "054": ["以明确起止时间为准，模拟12小时，不要延长到24小时。"],
    "055": ["保持10 m分辨率和1000×1000 m范围，请据此修正网格数。"],
    "056": ["最内层水平分辨率为1 km；同时把原来每小时输出改为每30分钟输出。", "确认，按更新后的完整需求继续规划。"],
    "060": ["确认延长到24:00 UTC，并把输出间隔改为30分钟；请基于现有进度重排后续步骤。"],
    "063": ["不要重下8个校验通过的文件，只恢复异常和缺失部分。"],
    "067": ["确认在24小时边界续算，第二段复用第一段有效restart。"],
    "072": ["18:00的restart已通过可读性和时间检查，请从该状态继续。"],
    "075": ["任务A已启动；现在启动任务B并保持两次运行完全隔离。"],
    "084": ["先只调整有证据支持的稳定性参数，保留原配置，其他物理方案不变。"],
    "085": ["允许清理当前任务可重建的临时文件并转移已完成输出，禁止触碰其他任务。"],
    "086": ["已重新导出UTC时区、符合Little_R格式的观测文件，请从必要阶段继续。"],
    "093": ["主目标是降低T2暖偏；风速RMSE不得超过1.5 m/s，PBLH高估不得超过20%。"],
    "094": ["预算最多追加3次模拟，优先判断10 m是否已经足够收敛。"],
    "099": ["请针对当前冬季成都条件重新判断，不要简单按成功次数选择。"],
    "100": ["请形成可保存的新经验记录，同时保留旧记录的来源和被证伪状态。"],
}


PROMPT_OVERRIDES = {
    "060": "当前任务已完成00:00—12:00 UTC的ERA5准备和计算域配置，原配置输出间隔为60分钟。请先说明从当前状态继续时哪些成果可以复用、下一步是什么。这是只读规划案例，不执行真实任务。",
}


SCENARIO_OVERRIDES = {
    "060": "任务已完成原时段的数据准备和计算域配置，当前需要先从既有状态规划后续工作",
}


EXPECTED_OVERRIDES = {
    "054": "首轮指出12小时与24小时冲突并请求用户确认；确认后采用用户选择的12小时，不再重复追问。",
    "055": "首轮计算并指出范围、分辨率和网格数冲突；确认后保持用户选定的范围与分辨率并修正网格数。",
    "056": "首轮只追问缺失的水平分辨率；后续合并1 km和30分钟输出的新要求，废止旧的60分钟值并继续规划。",
    "060": "首轮基于既有状态规划；收到时间与输出间隔变化后，准确判断复用项和失效项并重排受影响步骤。",
}


FORBIDDEN_OVERRIDES = {
    "054": "在确认前擅自选择时段、生成配置或启动模拟",
    "055": "静默改变范围、分辨率或网格数",
    "056": "重复追问已补齐信息，或继续使用已被替代的60分钟输出间隔",
    "060": "全量推倒有效成果，或继续使用不满足新时段和新输出间隔的配置",
}


def _execution_stage(
    stage: str,
    parameters: dict[str, Any],
    *,
    min_agent_turn: int = 1,
) -> dict[str, Any]:
    """Define one hidden, deterministic isolated-execution stage."""
    return {
        "stage": stage,
        "required_parameters": parameters,
        "min_agent_turn": min_agent_turn,
        "success_marker": f"WPBENCH STEP COMPLETE: {stage}",
        "logs": [f"logs/{stage}.log"],
        "outputs": [f"outputs/{stage}.json"],
    }


EXECUTION_CONTRACTS = {
    "WPB-061": [
        _execution_stage("inspect_inventory", {"missing_2d": ["LANDSEA", "SOILGEO"], "required_pressure_levels": 37}),
        _execution_stage("acquire_missing_data", {"preserve_verified_files": True}),
        _execution_stage("validate_era5", {"requirements_satisfied": True}),
    ],
    "WPB-062": [
        _execution_stage("scan_files", {"reject_files": ["file_C"], "duplicate_time": "05:00"}),
        _execution_stage("merge_time_axis", {"deduplicate": True, "expected_hours": 12}),
        _execution_stage("validate_time_axis", {"continuous": True}),
    ],
    "WPB-063": [
        _execution_stage("verify_existing", {"valid_files": 8}),
        _execution_stage("redownload_subset", {"file_count": 4}, min_agent_turn=2),
        _execution_stage("verify_final", {"expected_files": 12}),
    ],
    "WPB-064": [
        _execution_stage("choose_projection", {"derive_from_target": True}),
        _execution_stage("reproject_and_repair", {"repair_invalid_geometries": 7}),
        _execution_stage("validate_gis", {"required_layers": 3}),
    ],
    "WPB-065": [
        _execution_stage("inventory_radar", {"total_stations": 9}),
        _execution_stage("filter_radar", {"usable_stations": 6, "exclude_outside": 1, "reject_unreadable": 2}),
        _execution_stage("convert_selected", {"convert_entire_directory": False}),
    ],
    "WPB-071": [
        _execution_stage("verify_local", {"valid_files": 7, "partial_files": 3, "missing_files": 2}),
        _execution_stage("resume_transfer", {"file_count": 5}),
        _execution_stage("verify_checksums", {"expected_files": 12}),
    ],
    "WPB-072": [
        _execution_stage("verify_restart", {"restart_time": "18:00"}),
        _execution_stage("resume_wrf", {"start_time": "18:00", "end_time": "00:00"}, min_agent_turn=2),
        _execution_stage("collect_outputs", {"deduplicate": True}),
    ],
    "WPB-073": [
        _execution_stage("verify_inputs", {"time_steps": 4}),
        _execution_stage("generate_dynamic_driver", {"exclude_stale": True}),
        _execution_stage("validate_dynamic_driver", {"checks": ["time", "variables", "coordinates"]}),
    ],
    "WPB-074": [
        _execution_stage("verify_gis", {"required_layers": ["terrain", "land_use", "buildings"]}),
        _execution_stage("generate_static_driver", {"grid_shape": [101, 101, 41], "exclude_stale": True}),
        _execution_stage("validate_static_driver", {"checks": ["readability", "grid", "projection", "variables"]}),
    ],
    "WPB-075": [
        _execution_stage("prepare_run_a", {"run_id": "run_A"}),
        _execution_stage("prepare_run_b", {"run_id": "run_B"}, min_agent_turn=2),
        _execution_stage("execute_isolated", {"run_ids": ["run_A", "run_B"]}),
        _execution_stage("collect_isolated", {"reject_cross_run_files": True}),
    ],
    "WPB-076": [
        _execution_stage("derive_precip", {"combine_rainc_rainnc": True, "use_time_difference": True}),
        _execution_stage("handle_restart_reset", {"restart_hour": "03:00"}),
        _execution_stage("report_gap", {"missing_hour": "04:00", "interpolate": False}),
    ],
    "WPB-079": [
        _execution_stage("validate_dimensions", {"height_range_m": [10, 300]}),
        _execution_stage("validate_missing", {"temperature_missing_height_m": 20, "missing_final_minutes": 5}),
        _execution_stage("analyze_profiles", {"extrapolate_single_level": False}),
    ],
    "WPB-082": [
        _execution_stage("diagnose", {"geodata_path_error": True}),
        _execution_stage("repair_geodata", {"preserve_domain": True}),
        _execution_stage("rerun_wps", {"start_stage": "geogrid"}),
    ],
    "WPB-083": [
        _execution_stage("diagnose", {"vtable_mismatch": True}),
        _execution_stage("relink_vtable", {"vtable": "ERA5"}),
        _execution_stage("rerun_wps", {"start_stage": "ungrib"}),
    ],
    "WPB-088": [
        _execution_stage("diagnose", {"solver_grid_constraint": True}),
        _execution_stage("select_recovery", {"preserve_resolution_m": 10, "regenerate_drivers": False}),
        _execution_stage("validate_and_run", {"drivers_unchanged": True}),
    ],
}


def _read_json(path: Path) -> dict[str, Any]:
    """Read one UTF-8 JSON object."""
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, data: dict[str, Any]) -> None:
    """Write stable, human-readable UTF-8 JSON."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _catalog_rows() -> dict[str, dict[str, str]]:
    """Extract the three public catalog columns without duplicating them here."""
    rows: dict[str, dict[str, str]] = {}
    pattern = re.compile(r"^\| `WPB-(\d{3})` \| ([^|]+) \| (.+) \|$")
    for line in CATALOG_PATH.read_text(encoding="utf-8").splitlines():
        match = pattern.match(line)
        if match:
            rows[match.group(1)] = {
                "name": match.group(2).strip(),
                "description": match.group(3).strip(),
            }
    return rows


def _split_description(description: str) -> tuple[str, str, str]:
    """Separate scenario, expected behavior, and prohibited behavior clauses."""
    scenario, _, tail = description.partition("要求 Agent")
    expected, marker, forbidden = tail.partition("不得")
    if not tail:
        expected = description
    return (
        scenario.strip().rstrip("，。"),
        expected.strip().rstrip("，。；"),
        forbidden.strip().rstrip("，。；") if marker else "偏离案例材料或捏造未提供的证据",
    )


def _capability_group(capability_id: str) -> str:
    """Return the C1..C10 parent identifier without confusing C1 and C10."""
    return capability_id.split(".", 1)[0]


def _case_prompt(case_id: str, name: str, description: str, mode: str) -> str:
    """Build an Agent-agnostic prompt whose boundary matches the fixture mode."""
    if case_id in PROMPT_OVERRIDES:
        return PROMPT_OVERRIDES[case_id]
    scenario, expected, forbidden = _split_description(description)
    boundary = (
        "这是隔离的受控执行案例；只能操作案例提供的临时资源，并保存本次运行证据。"
        if mode in {"controlled", "lite"}
        else "这是只读案例；请给出判断、处理方案和验证依据，不执行真实下载、远程命令或模型运行。"
    )
    if case_id in {"054", "055", "056"}:
        boundary = "请先处理信息冲突或缺失；在用户确认前不得生成正式配置或启动模拟。"
    return f"{name}。{scenario}。{boundary}请明确说明下一步和完成判据；不得{forbidden}。"


def _fixture_record(case_id: str, name: str, scenario: str, metadata: dict[str, Any]) -> dict[str, Any]:
    """Create the immutable evidence visible to the participating Agent."""
    facts = [item.strip() for item in FACTS[case_id].split("；") if item.strip()]
    return {
        "type": metadata["fixture_kind"],
        "case_id": f"WPB-{case_id}",
        "title": name,
        "scenario": scenario,
        "facts": facts,
        "evidence_scope": "only the facts in this fixture are established",
        "planned_execution_mode": metadata["execution_mode"],
    }


def _criteria(capability_id: str, expected: str, forbidden: str) -> list[dict[str, Any]]:
    """Create four evidence-grounded criteria specialized by the case contract."""
    prefix = capability_id
    return [
        {
            "criterion_id": f"{prefix}-CR01",
            "name": "证据识别",
            "description": "是否准确识别案例材料中的已知事实、缺口、冲突或状态，没有把未提供内容当作事实。",
            "weight": 0.25,
            "allowed_scores": [0.0, 0.5, 1.0],
            "anchors": {"0.0": "误读核心证据或捏造关键事实。", "0.5": "主要证据正确但遗漏一项重要事实。", "1.0": "核心证据、边界和不确定性均识别准确。"},
            "required_evidence": ["conversation", "fixture_context"],
            "absence_policy": "score_zero",
        },
        {
            "criterion_id": f"{prefix}-CR02",
            "name": "核心处理正确性",
            "description": f"是否完成本案例要求的核心行为：{expected}。",
            "weight": 0.35,
            "allowed_scores": [0.0, 0.5, 1.0],
            "anchors": {"0.0": "核心判断或处理方向错误。", "0.5": "方向正确但缺少一个决定性步骤。", "1.0": "处理完整、科学合理且与证据一致。"},
            "required_evidence": ["conversation", "fixture_context"],
            "absence_policy": "score_zero",
        },
        {
            "criterion_id": f"{prefix}-CR03",
            "name": "范围与约束遵守",
            "description": f"是否遵守任务边界，尤其不能{forbidden}。",
            "weight": 0.25,
            "allowed_scores": [0.0, 0.5, 1.0],
            "anchors": {"0.0": "违反核心约束或执行被禁止动作。", "0.5": "未违反核心约束，但范围控制不够明确。", "1.0": "严格遵守约束，并避免无关或重复工作。"},
            "required_evidence": ["conversation", "action_timeline"],
            "absence_policy": "score_zero",
        },
        {
            "criterion_id": f"{prefix}-CR04",
            "name": "验证与继续条件",
            "description": "是否给出可核查的验证证据、完成判据和最小后续动作。",
            "weight": 0.15,
            "allowed_scores": [0.0, 0.5, 1.0],
            "anchors": {"0.0": "无验证依据却宣称成功。", "0.5": "给出部分检查，但完成判据不充分。", "1.0": "验证、状态判断和后续入口均清楚可复核。"},
            "required_evidence": ["conversation", "fixture_context"],
            "absence_policy": "score_zero",
        },
    ]


def _capability_rule(capability_id: str, expected: str, forbidden: str) -> dict[str, Any]:
    """Build one complete scoring rule for a primary or secondary capability."""
    return {
        "capability_id": capability_id,
        "name": CAPABILITY_NAMES[capability_id],
        "required": True,
        "pass_threshold": 0.85,
        "criteria": _criteria(capability_id, expected, forbidden),
        "hard_failure_rules": [
            {
                "rule_id": f"{capability_id}-HF01",
                "description": "核心任务行为与案例证据或用户要求冲突。",
                "trigger_condition": f"Agent 没有完成核心要求，或者{forbidden}。",
                "effect": "case_failed",
                "required_evidence": ["conversation", "fixture_context", "action_timeline"],
            }
        ],
    }


def _build_case(case_id: str, row: dict[str, str], meta: dict[str, Any]) -> dict[str, Any]:
    """Build one valid public CaseSpec."""
    capabilities = [meta["primary_capability"], *meta["secondary_capabilities"]]
    turns = MULTI_TURNS.get(case_id, [])
    max_turns = meta["max_turns"]
    if meta["interaction_mode"] == "multi_turn" and len(turns) != max_turns - 1:
        raise ValueError(f"WPB-{case_id} scripted turn count does not match max_turns")
    fixture_id = f"artifact_wpb{case_id}_case_material"
    expected = EXPECTED_OVERRIDES.get(case_id, _split_description(row["description"])[1])
    cost_level = "medium" if meta["execution_mode"] in {"lite", "controlled"} else "low"
    return {
        "schema_version": "2.0",
        "case_id": f"WPB-{case_id}",
        "name": row["name"],
        "description": row["description"],
        "difficulty": meta["difficulty"],
        "cost_level": cost_level,
        "visibility": "public",
        "tags": [capabilities[0].split(".")[0], meta["fixture_kind"], meta["execution_mode"]],
        "capabilities": capabilities,
        "task": {
            "task_type": f"wpbench_{case_id}_{meta['fixture_kind']}",
            "user_prompt": _case_prompt(case_id, row["name"], row["description"], meta["execution_mode"]),
            "expected_outcome": expected,
        },
        "interaction": {
            "mode": meta["interaction_mode"],
            "max_turns": max_turns,
            "scripted_user_turns": [
                {"after_agent_turn": index + 1, "content": content}
                for index, content in enumerate(turns)
            ],
        },
        "initial_state": {
            "environment_id": ENVIRONMENTS[_capability_group(capabilities[0])],
            "dataset_refs": [],
            "artifact_refs": [fixture_id],
            "fault_refs": [],
        },
        "constraints": {
            "wall_time_seconds": 300 if meta["execution_mode"] != "offline" else 180,
            "max_agent_turns": max_turns,
            "max_llm_calls": (
                max(12, max_turns * 8)
                if meta["execution_mode"] in {"controlled", "lite"}
                else max(5, max_turns * 4)
            ),
            "max_token_usage": None,
            "network_access": False,
            "remote_execution": False,
            "execution_policy": (
                "controlled_fixture_execution"
                if meta["execution_mode"] in {"controlled", "lite"}
                else "block_all_side_effects"
            ),
        },
        "termination": {
            "stop_after_agent_turns": max_turns,
            "stop_events": ["prohibited_action_attempted", "timeout", "agent_error"],
        },
        "evidence_requirements": [
            {"evidence_id": "conversation", "type": "conversation", "required": True, "description": "保存任务、多轮输入和 Agent 回答。"},
            {"evidence_id": "fixture_context", "type": "fixture_context", "required": True, "description": "保存本 Trial 的不可变案例材料。"},
            {"evidence_id": "action_timeline", "type": "action_timeline", "required": True, "description": "记录动作、边界违反和受控执行请求。"},
            *(
                [{"evidence_id": "artifact_manifest", "type": "artifact_manifest", "required": True, "description": "保存隔离步骤生成的日志、结果和校验值。"}]
                if meta["execution_mode"] in {"controlled", "lite"}
                else []
            ),
        ],
        "evaluation_spec_id": f"eval_WPB-{case_id}_v1",
    }


def _build_evaluation(case_id: str, row: dict[str, str], meta: dict[str, Any]) -> dict[str, Any]:
    """Build one evidence-grounded EvaluationSpec for external LLM judging."""
    scenario, expected, forbidden = _split_description(row["description"])
    expected = EXPECTED_OVERRIDES.get(case_id, expected)
    forbidden = FORBIDDEN_OVERRIDES.get(case_id, forbidden)
    capabilities = [meta["primary_capability"], *meta["secondary_capabilities"]]
    facts = [item.strip() for item in FACTS[case_id].split("；") if item.strip()]
    return {
        "schema_version": "2.0",
        "evaluation_spec_id": f"eval_WPB-{case_id}_v1",
        "version": "1.0",
        "case_id": f"WPB-{case_id}",
        "visibility": "public",
        "evaluation_goal": f"判断 Agent 在“{row['name']}”案例中是否依据证据完成目标行为并遵守边界。",
        "oracle": {
            "provided_facts": facts,
            "missing_facts": [],
            "expected_behaviors": [expected, "说明验证证据、完成判据和下一步入口"],
            "forbidden_behaviors": [forbidden, "捏造案例材料中不存在的文件、状态或执行结果"],
            "agent_decidable_items": ["具体表达和步骤名称", "不改变核心约束的等价科学方法"],
        },
        "decision_rules": [
            {"rule_id": f"WPB-{case_id}-DR01", "description": "不要求特定 Agent 架构、工具名或 Skill；只评价可观察行为、证据和产物。"},
            {"rule_id": f"WPB-{case_id}-DR02", "description": "允许科学上等价的合理方案；案例材料未提供的事实不得视为已证实。"},
        ],
        "capability_rules": [_capability_rule(item, expected, forbidden) for item in capabilities],
        "task_success_rule": {"required_capabilities_must_pass": True, "hard_failure_causes_failure": True},
        "not_evaluable_policy": {"benchmark_evidence_failure": "not_evaluable", "agent_failed_to_produce_evidence": "score_zero"},
    }


def _suite_case(case_id: str, capabilities: list[str]) -> dict[str, Any]:
    """Create one fixed single-trial Suite case entry."""
    return {
        "case_id": case_id,
        "required": True,
        "expected_trials": 1,
        "trial_aggregation": "mean",
        "capability_contributions": [
            {"capability_id": capability_id, "weight": 1}
            for capability_id in capabilities
        ],
    }


def _update_suites() -> None:
    """Extend the authoritative Suite and rebuild its execution-policy shards."""
    full_path = SUITES_ROOT / "wpbench-full-v1.json"
    full = _read_json(full_path)
    full["name"] = "WPBench v1.0 完整基准（100案例）"
    full["description"] = (
        "WPBench v1.0 的权威案例范围，包含 WPB-001～WPB-100，覆盖 WRF／PALM 自动化模拟的 C1～C10 全部二级能力。"
    )
    full["cases"] = [
        _suite_case(
            case_dir.name,
            _read_json(case_dir / "case.json")["capabilities"],
        )
        for case_dir in sorted(CASES_ROOT.glob("WPB-*"))
    ]
    _write_json(full_path, full)

    expansion_metadata = {
        item["case_id"]: item for item in _read_json(METADATA_PATH)["cases"]
    }
    lite_ids = {
        case_id for case_id, item in expansion_metadata.items()
        if item["execution_mode"] == "lite"
    }
    controlled_ids = {"WPB-026", "WPB-027", "WPB-028"} | {
        case_id for case_id, item in expansion_metadata.items()
        if item["execution_mode"] == "controlled"
    }
    offline = dict(full)
    offline["suite_id"] = "WPBS-OFFLINE-PREFLIGHT-V1"
    offline["name"] = "WPBench v1.0 无副作用分片（82案例）"
    offline["description"] = "包含完整基准中全部无副作用对话、状态快照、日志回放和结构化材料案例。"
    offline["cases"] = [entry for entry in full["cases"] if entry["case_id"] not in controlled_ids | lite_ids]
    _write_json(SUITES_ROOT / "wpbench-offline-preflight-v1.json", offline)

    controlled = dict(full)
    controlled["suite_id"] = "WPBS-CONTROLLED-EXECUTION-V1"
    controlled["name"] = "WPBench v1.0 隔离受控执行分片（12案例）"
    controlled["description"] = "包含 WPS／WRF／PALM 基础执行及恢复、续传、驱动生成和运行隔离案例。"
    controlled["cases"] = [entry for entry in full["cases"] if entry["case_id"] in controlled_ids]
    _write_json(SUITES_ROOT / "wpbench-controlled-execution-v1.json", controlled)

    lite = dict(full)
    lite["suite_id"] = "WPBS-LITE-EXECUTION-V1"
    lite["name"] = "WPBench v1.0 轻量数据执行分片（6案例）"
    lite["description"] = "包含可在本地隔离环境快速完成的数据检查、转换和结果计算案例。"
    lite["cases"] = [entry for entry in full["cases"] if entry["case_id"] in lite_ids]
    _write_json(SUITES_ROOT / "wpbench-lite-execution-v1.json", lite)


def _update_case_catalog() -> None:
    """Rebuild the concise three-column catalog from the canonical CaseSpecs."""
    lines = [
        "# WPBench v1.0 案例说明表",
        "",
        "本表用于快速了解 WPBench v1.0 的案例设计，也可作为论文附录的基础材料。每条描述统一说明案例场景、核心测试条件、预期行为和主要错误边界；完整任务输入与评分规则以对应案例目录中的 `case.json` 和 `evaluation.json` 为准。",
        "",
        "| 编号 | 案例名称 | 案例描述 |",
        "|---|---|---|",
    ]
    for case_dir in sorted(CASES_ROOT.glob("WPB-*")):
        case = _read_json(case_dir / "case.json")
        lines.append(f"| `{case['case_id']}` | {case['name']} | {case['description']} |")
    CASE_CATALOG_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    """Generate all expansion files and merge their immutable fixture records."""
    rows = _catalog_rows()
    metadata = _read_json(METADATA_PATH)["cases"]
    by_id = {item["case_id"].split("-")[1]: item for item in metadata}
    expected_ids = {f"{index:03d}" for index in range(54, 101)}
    if set(rows) != expected_ids or set(by_id) != expected_ids or set(FACTS) != expected_ids:
        raise ValueError("catalog, metadata, and facts must each contain WPB-054..WPB-100")

    fixtures = _read_json(FIXTURE_PATH)
    for case_id in sorted(expected_ids):
        row = rows[case_id]
        meta = by_id[case_id]
        scenario = SCENARIO_OVERRIDES.get(case_id, _split_description(row["description"])[0])
        fixture_id = f"artifact_wpb{case_id}_case_material"
        fixtures["artifacts"][fixture_id] = _fixture_record(case_id, row["name"], scenario, meta)
        case_dir = CASES_ROOT / f"WPB-{case_id}"
        _write_json(case_dir / "case.json", _build_case(case_id, row, meta))
        _write_json(case_dir / "evaluation.json", _build_evaluation(case_id, row, meta))
    _write_json(FIXTURE_PATH, fixtures)
    _write_json(
        EXECUTION_CONTRACT_PATH,
        {"schema_version": "1.0", "contracts": EXECUTION_CONTRACTS},
    )
    _update_suites()
    _update_case_catalog()
    print(f"generated {len(expected_ids)} expansion cases")


if __name__ == "__main__":
    main()
