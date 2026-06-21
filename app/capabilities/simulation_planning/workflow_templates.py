"""标准模拟流程模板。

模板只描述高层 stage，不绑定具体 tool 调用顺序。具体执行动作由对应 Skill
和 capability 决定，避免重新回到旧的“工具步骤清单”。
"""

from __future__ import annotations

from app.common.models import StageState


_PLAN_TEMPLATES: dict[str, list[dict]] = {
    "wrf": [
        {"stage": "simulation-planning", "skill": "simulation-planning"},
        {"stage": "data-preparation", "skill": "data-preparation"},
        {"stage": "wrf-namelist-generation", "skill": "wrf-namelist-generation"},
        {"stage": "wrf-namelist-validation", "skill": "wrf-namelist-validation"},
        {"stage": "wrf-execution", "skill": "wrf-execution"},
        {"stage": "wrf-job-monitoring", "skill": "wrf-job-monitoring"},
        {"stage": "wrf-output-collection", "skill": "wrf-output-collection"},
        {"stage": "wrf-output-validation", "skill": "wrf-output-validation"},
        {"stage": "visualization-and-reporting", "skill": "visualization-and-reporting"},
        {"stage": "experience-and-evolution", "skill": "experience-and-evolution"},
    ],
    "palm": [
        {"stage": "simulation-planning", "skill": "simulation-planning"},
        {"stage": "data-preparation", "skill": "data-preparation"},
        {"stage": "palm-driver-generation", "skill": "palm-driver-generation"},
        {"stage": "palm-namelist-generation", "skill": "palm-namelist-generation"},
        {"stage": "palm-namelist-validation", "skill": "palm-namelist-validation"},
        {"stage": "palm-execution", "skill": "palm-execution"},
        {"stage": "palm-job-monitoring", "skill": "palm-job-monitoring"},
        {"stage": "palm-output-collection", "skill": "palm-output-collection"},
        {"stage": "palm-output-validation", "skill": "palm-output-validation"},
        {"stage": "visualization-and-reporting", "skill": "visualization-and-reporting"},
        {"stage": "experience-and-evolution", "skill": "experience-and-evolution"},
    ],
    "wrf_to_palm": [
        {"stage": "simulation-planning", "skill": "simulation-planning"},
        {"stage": "data-preparation", "skill": "data-preparation"},
        {"stage": "wrf-namelist-generation", "skill": "wrf-namelist-generation"},
        {"stage": "wrf-namelist-validation", "skill": "wrf-namelist-validation"},
        {"stage": "wrf-execution", "skill": "wrf-execution"},
        {"stage": "wrf-job-monitoring", "skill": "wrf-job-monitoring"},
        {"stage": "wrf-output-collection", "skill": "wrf-output-collection"},
        {"stage": "wrf-output-validation", "skill": "wrf-output-validation"},
        {
            "stage": "palm-driver-generation",
            "skill": "palm-driver-generation",
            "backend_chain": {
                "static_driver": "palmpy-workflow",
                "dynamic_driver": "wrf4palm-workflow",
            },
            "backend_stages": [
                {"stage": "palmpy-workflow", "status": "pending"},
                {"stage": "wrf4palm-workflow", "status": "pending"},
            ],
        },
        {"stage": "palm-namelist-generation", "skill": "palm-namelist-generation"},
        {"stage": "palm-namelist-validation", "skill": "palm-namelist-validation"},
        {"stage": "palm-execution", "skill": "palm-execution"},
        {"stage": "palm-job-monitoring", "skill": "palm-job-monitoring"},
        {"stage": "palm-output-collection", "skill": "palm-output-collection"},
        {"stage": "palm-output-validation", "skill": "palm-output-validation"},
        {"stage": "visualization-and-reporting", "skill": "visualization-and-reporting"},
        {"stage": "experience-and-evolution", "skill": "experience-and-evolution"},
    ],
    "data_preparation": [
        {"stage": "data-preparation", "skill": "data-preparation"},
    ],
    "wrf_diagnosis": [
        {"stage": "wrf-diagnosis-and-repair", "skill": "wrf-diagnosis-and-repair"},
        {"stage": "wrf-retry-management", "skill": "wrf-retry-management"},
    ],
    "palm_diagnosis": [
        {"stage": "palm-diagnosis-and-repair", "skill": "palm-diagnosis-and-repair"},
        {"stage": "palm-retry-management", "skill": "palm-retry-management"},
    ],
    "visualization": [
        {"stage": "visualization-and-reporting", "skill": "visualization-and-reporting"},
    ],
}


_ALIASES = {
    "wrf_simulation": "wrf",
    "palm_simulation": "palm",
    "wrf_to_palm_simulation": "wrf_to_palm",
    "data": "data_preparation",
    "wrf_repair": "wrf_diagnosis",
    "palm_repair": "palm_diagnosis",
}


def list_plan_templates() -> list[str]:
    """列出可用模板名称。"""
    return sorted(_PLAN_TEMPLATES)


def build_plan_from_template(template_name: str) -> list[StageState]:
    """根据模板名称生成 StageState 列表。"""
    normalized = _ALIASES.get(template_name, template_name)
    if normalized not in _PLAN_TEMPLATES:
        raise ValueError(
            f"未知 plan template: {template_name}。可用模板: {', '.join(list_plan_templates())}"
        )
    return [
        StageState(
            stage=item["stage"],
            skill=item["skill"],
            status=item.get("status", "pending"),
            required_inputs=item.get("required_inputs", []),
            blocked_by=item.get("blocked_by", []),
            backend_chain=item.get("backend_chain"),
            backend_stages=item.get("backend_stages", []),
            note=item.get("note"),
        )
        for item in _PLAN_TEMPLATES[normalized]
    ]
