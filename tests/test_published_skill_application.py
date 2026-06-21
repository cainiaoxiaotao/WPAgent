import json

from agent.evolution import skill_registry
from agent.evolution.utils import atomic_write_json
from agent.output import init_output
from agent.tools.wrf_tools import _handle_generate_namelist


def test_generate_namelist_applies_only_published_skill(monkeypatch, tmp_path):
    init_output(str(tmp_path / "logs"))
    knowledge_root = tmp_path / "knowledge"
    monkeypatch.setattr(skill_registry, "DEFAULT_KNOWLEDGE_ROOT", knowledge_root)
    atomic_write_json(
        knowledge_root / "skills" / "skill_timestep.json",
        {
            "id": "skill_timestep",
            "title": "Conservative timestep",
            "summary": "Use a tested timestep for a 9 km single-domain case.",
            "status": "published",
            "version": 1,
            "conditions": {"stage": "wrf", "max_dom": 1, "inner_dx_m": 9000},
            "recommended_params": {"time_step": 30},
            "evidence": ["trace:test/run"],
            "evaluation": {"passed": True, "score": 1.0},
        },
    )
    params = {
        "max_dom": 1,
        "start_year": [2025],
        "start_month": [1],
        "start_day": [8],
        "start_hour": [0],
        "end_year": [2025],
        "end_month": [1],
        "end_day": [8],
        "end_hour": [3],
        "dx": [9000],
        "dy": [9000],
        "e_we": [61],
        "e_sn": [61],
        "parent_grid_ratio": [1],
    }

    result = json.loads(_handle_generate_namelist.entrypoint(
        config_dir=str(tmp_path / "config"),
        params_json=json.dumps(params),
        case_id="skill-case",
    ))

    assert result["status"] == "succeeded"
    assert result["params_used"]["time_step"] == 30
    assert result["applied_skills"][0]["skill_id"] == "skill_timestep"
    provenance = json.loads(
        (tmp_path / "config" / "parameter_provenance.json").read_text(encoding="utf-8")
    )
    assert provenance["parameters"]["time_step"]["source_type"] == "skill"
