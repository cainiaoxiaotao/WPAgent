import json

from agent.evolution.provenance import ParameterProvenance


def test_parameter_provenance_preserves_source_and_effective_value(tmp_path):
    provenance = ParameterProvenance()
    params = {"max_dom": 4}
    provenance.seed_user(params)
    provenance.fill_missing(
        params,
        {"mp_physics": [8, 8, 8, 8]},
        source_type="scenario",
        source_id="chengdu_4nest",
        reason="verified",
    )
    provenance.ensure_defaults({"time_step": 60})
    provenance.update_value("max_dom", 4)

    path = tmp_path / "parameter_provenance.json"
    provenance.write(path)
    data = json.loads(path.read_text(encoding="utf-8"))

    assert data["parameters"]["max_dom"]["source_type"] == "user"
    assert data["parameters"]["mp_physics"]["source_id"] == "chengdu_4nest"
    assert data["parameters"]["time_step"]["source_type"] == "default"
