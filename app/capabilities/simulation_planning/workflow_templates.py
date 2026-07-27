"""标准模拟流程模板。

模板只描述可传给 create_workflow_steps 的高层步骤，不绑定具体工具调用顺序。
"""

from __future__ import annotations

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
        {"stage": "simulation-optimization", "skill": "simulation-optimization"},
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
        {"stage": "simulation-optimization", "skill": "simulation-optimization"},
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
        {"stage": "simulation-optimization", "skill": "simulation-optimization"},
        {"stage": "visualization-and-reporting", "skill": "visualization-and-reporting"},
        {"stage": "experience-and-evolution", "skill": "experience-and-evolution"},
    ],
    "data_preparation": [
        {"stage": "data-preparation", "skill": "data-preparation"},
    ],
    "wrf_diagnosis": [
        {"stage": "recovery-management", "skill": "recovery-management"},
    ],
    "palm_diagnosis": [
        {"stage": "recovery-management", "skill": "recovery-management"},
    ],
    "visualization": [
        {"stage": "visualization-and-reporting", "skill": "visualization-and-reporting"},
    ],
    "optimization": [
        {"stage": "simulation-optimization", "skill": "simulation-optimization"},
    ],
}


_ALIASES = {
    "wrf_simulation": "wrf",
    "palm_simulation": "palm",
    "wrf_to_palm_simulation": "wrf_to_palm",
    "data": "data_preparation",
    "wrf_repair": "wrf_diagnosis",
    "palm_repair": "palm_diagnosis",
    "simulation_optimization": "optimization",
}


def list_plan_templates() -> list[str]:
    """列出可用模板名称。"""
    return sorted(_PLAN_TEMPLATES)


def build_plan_from_template(template_name: str) -> list[dict]:
    """根据模板名称生成当前 WorkflowStep 输入契约使用的定义列表。"""
    normalized = _ALIASES.get(template_name, template_name)
    if normalized not in _PLAN_TEMPLATES:
        raise ValueError(
            f"未知 plan template: {template_name}。可用模板: {', '.join(list_plan_templates())}"
        )
    definitions: list[dict] = []
    for item in _PLAN_TEMPLATES[normalized]:
        metadata = {
            key: item[key]
            for key in (
                "required_inputs",
                "blocked_by",
                "backend_chain",
                "backend_stages",
                "note",
            )
            if item.get(key) not in (None, [], {})
        }
        definition = {
            "title": item["stage"],
            "description": f"由 {item['skill']} Skill 推进该阶段。",
            "skill_refs": [item["skill"]],
            "lifecycle_status": item.get("status", "pending"),
        }
        if metadata:
            definition["metadata"] = metadata
        definitions.append(definition)
    return definitions
