import json

from agent.tools.wrf_tools import _handle_generate_namelist


def test_generate_namelist_writes_parameter_provenance(tmp_path):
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
        "parent_grid_ratio": [1]
    }
    result = _handle_generate_namelist.entrypoint(
        config_dir=str(tmp_path),
        params_json=json.dumps(params),
        case_id="test-case",
    )
    data = json.loads(result)

    assert data["status"] == "succeeded"
    provenance_path = tmp_path / "parameter_provenance.json"
    assert provenance_path.exists()
    provenance = json.loads(provenance_path.read_text(encoding="utf-8"))
    assert provenance["parameters"]["dx"]["source_type"] == "user"
    assert provenance["parameters"]["time_step"]["source_type"] == "default"
