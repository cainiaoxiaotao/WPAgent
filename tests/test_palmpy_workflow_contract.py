"""PALMPY 工作流边界的回归测试。"""

import json
import shlex
from types import SimpleNamespace

import pytest

from agent.tools.knowledge.tools import KNOWLEDGE_DIR, _handle_query_knowledge
from agent.tools.palm.tools import (
    GENERATE_PALMPY_CONFIG_SCHEMA,
    PREPARE_WRF4PALM_DATA_SCHEMA,
    UPLOAD_PALM_DATA_SCHEMA,
    VALIDATE_PALM_CONFIG_SCHEMA,
    _handle_generate_palmpy_config,
    _handle_prepare_wrf4palm_data,
    _handle_upload_palm_data,
    _handle_validate_palm_config,
    _build_vars_dict,
    _choose_wrf_domain,
    _derive_wrf4palm_vertical,
    _render_template,
    _normalize_palmpy_input_contract,
    _remote_artifact_inputs,
    _validate_palm_namelist_file,
    _wrf_domain_from_name,
)
from agent.tools.palm.diagnose_log import _handle_diagnose_palm_log
from app.services.namelist_renderer import _FALLBACK_PALM, _FALLBACK_WRF4PALM
from agent.tools.remote_control.tools import _managed_config_mutation_error
from app.functions.provider_palm import (
    _build_palm_launch_command,
    _parse_palm_model_seconds,
    _read_palm_namelist_contract,
    _stage_palm_auxiliary_inputs,
    _stage_palm_driver_inputs,
    _verify_wrf4palm_time_contract,
)


class _RemoteInputExecutor:
    """记录远程暂存命令，并模拟 NetCDF 可读性检查成功。"""

    def __init__(self):
        self.commands = []

    def execute(self, command, timeout=300):
        self.commands.append(command)
        if "surface_names" in command:
            return 0, json.dumps({
                "passed": True,
                "errors": [],
                "warnings": [],
                "stats": {"surface_fraction_sum": 1.0},
            }), ""
        if "required_vars =" in command:
            return 0, json.dumps({
                "passed": True,
                "errors": [],
                "warnings": [],
                "stats": {},
            }), ""
        if "from netCDF4 import Dataset" in command:
            return 0, "3 12", ""
        return 0, "", ""


class _WrfTimeExecutor:
    """模拟远程 wrfout 时间清单。"""

    def __init__(self, times):
        self.times = times

    def execute(self, command, timeout=300):
        return 0, json.dumps({
            "files": ["/run/wrfout_d04"],
            "times": self.times,
            "errors": [],
        }), ""


def test_palmpy_tool_schemas_expose_only_workflow_inputs():
    """LLM 只应看到业务参数，不应自行填写生命周期上下文。"""
    generate = _handle_generate_palmpy_config.to_dict()
    validate = _handle_validate_palm_config.to_dict()
    upload = _handle_upload_palm_data.to_dict()

    assert generate["parameters"] == GENERATE_PALMPY_CONFIG_SCHEMA
    assert validate["parameters"] == VALIDATE_PALM_CONFIG_SCHEMA
    assert upload["parameters"] == UPLOAD_PALM_DATA_SCHEMA
    assert "palmpy_dhm_local_path" in (
        generate["parameters"]["properties"]["params_json"]["description"]
    )
    for schema in (generate, validate, upload):
        assert "project_id" not in schema["parameters"]["properties"]
        assert "simulation_case_id" not in schema["parameters"]["properties"]


def test_wrf4palm_and_diagnosis_schemas_expose_new_contract_names():
    """WRF 域选择和 SoftwareRun 日志目录必须明确暴露给 LLM。"""
    prepare = _handle_prepare_wrf4palm_data.to_dict()["parameters"]
    diagnose = _handle_diagnose_palm_log.to_dict()["parameters"]

    assert prepare == PREPARE_WRF4PALM_DATA_SCHEMA
    assert "wrf_domain" in prepare["properties"]
    assert "wrf_project_id" in prepare["required"]
    assert "wrf_conversation_id" in prepare["required"]
    assert "wrf_artifact_id" in prepare["required"]
    assert "software_run_dir" in diagnose["properties"]
    assert "trial_dir" not in diagnose["properties"]


def test_palmpy_knowledge_uses_v4_knowledge_directory():
    """query_knowledge 必须能读取 V4/knowledge 下的 PALMPY 文档。"""
    result = json.loads(_handle_query_knowledge.entrypoint(topic="palm/palmpy_config"))

    assert KNOWLEDGE_DIR.name == "knowledge"
    assert result["found"] is True
    assert "工具参数与 INI 字段的边界" in result["content"]


def test_ssh_guard_blocks_managed_config_mutation():
    """通用 SSH 可查看配置，但不能创建或改写受管配置。"""
    assert _managed_config_mutation_error("cat palmpy.ini") is None
    assert _managed_config_mutation_error("grep xlen palmpy.ini") is None
    assert _managed_config_mutation_error("cat > palmpy.ini <<'EOF'") is not None
    assert _managed_config_mutation_error("python3 write_palmpy.py palmpy.ini") is not None


def test_palmpy_input_roles_get_distinct_remote_names(tmp_path):
    """同名的本地处理结果不能在远程快照中互相覆盖。"""
    terrain_dir = tmp_path / "terrain"
    landuse_dir = tmp_path / "landuse"
    terrain_dir.mkdir()
    landuse_dir.mkdir()
    terrain = terrain_dir / "clip_raster_output.tif"
    landuse = landuse_dir / "clip_raster_output.tif"
    terrain.write_bytes(b"terrain")
    landuse.write_bytes(b"landuse")

    normalized, errors = _normalize_palmpy_input_contract({
        "enable_terrain": True,
        "enable_landcover": True,
        "enable_buildings_2d": False,
        "palmpy_dhm_local_path": str(terrain),
        "palmpy_landuse_local_path": str(landuse),
    })

    assert errors == []
    assert normalized["palmpy_dhm_file"] == "terrain.tif"
    assert normalized["palmpy_landuse_file"] == "landuse.tif"


def test_palmpy_building_defaults_to_shapefile_name(tmp_path):
    """PALMPY 建筑输入必须保留 shapefile 文件名，不能默认成 GeoJSON。"""
    building = tmp_path / "buildings.shp"
    building.write_bytes(b"shape")
    for suffix in (".dbf", ".shx", ".prj"):
        building.with_suffix(suffix).write_bytes(b"sidecar")

    normalized, errors = _normalize_palmpy_input_contract({
        "enable_terrain": False,
        "enable_landcover": False,
        "enable_buildings_2d": True,
        "palmpy_building_local_path": str(building),
    })

    assert errors == []
    assert normalized["palmpy_building_file"] == "buildings.shp"


def test_palmpy_building_rejects_geojson_for_palmpy(tmp_path):
    """PALMPY gebaeudefoots 不能使用 GeoJSON，避免远程 OGR 打不开。"""
    building = tmp_path / "buildings.geojson"
    building.write_text('{"type":"FeatureCollection","features":[]}', encoding="utf-8")

    _, errors = _normalize_palmpy_input_contract({
        "enable_terrain": False,
        "enable_landcover": False,
        "enable_buildings_2d": True,
        "palmpy_building_local_path": str(building),
    })

    assert any("shapefile" in error for error in errors)


def test_palm_namelist_writes_psolver_alias():
    """psolver 别名必须进入 PALM namelist，避免默认 poisfft。"""
    variables = _build_vars_dict({"psolver": "multigrid"})
    content = _render_template(_FALLBACK_PALM, variables)

    assert "psolver              = 'multigrid'," in content


def test_palmpy_input_contract_rejects_explicit_name_collision(tmp_path):
    """显式配置相同远程文件名时必须在运行前失败。"""
    terrain = tmp_path / "terrain.tif"
    landuse = tmp_path / "landuse.tif"
    terrain.write_bytes(b"terrain")
    landuse.write_bytes(b"landuse")

    _, errors = _normalize_palmpy_input_contract({
        "enable_terrain": True,
        "enable_landcover": True,
        "enable_buildings_2d": False,
        "palmpy_dhm_local_path": str(terrain),
        "palmpy_landuse_local_path": str(landuse),
        "palmpy_dhm_file": "same.tif",
        "palmpy_landuse_file": "same.tif",
    })

    assert any("不能使用相同的远程文件名" in error for error in errors)


def test_palm_driver_inputs_use_canonical_palmrun_names():
    """静态和动态驱动必须按 PALM I/O 规则绑定到当前 run_id。"""
    executor = _RemoteInputExecutor()

    result = _stage_palm_driver_inputs(
        executor,
        {
            "palm_static_driver": ["/source/case_static"],
            "palm_dynamic_driver": ["/source/case_dynamic"],
        },
        "/palm/JOBS/swrun_1/INPUT",
        "swrun_1",
    )

    assert result["passed"] is True
    assert result["files"] == {
        "palm_static_driver": "/palm/JOBS/swrun_1/INPUT/swrun_1_static",
        "palm_dynamic_driver": "/palm/JOBS/swrun_1/INPUT/swrun_1_dynamic",
    }
    commands = "\n".join(executor.commands)
    assert shlex.quote("/palm/JOBS/swrun_1/INPUT/swrun_1_static") in commands
    assert shlex.quote("/palm/JOBS/swrun_1/INPUT/swrun_1_dynamic") in commands


def test_palm_driver_artifact_must_reference_remote_file(monkeypatch):
    """PALM driver Artifact 不能只登记远程目录，否则会把目录当输入文件。"""
    artifact = SimpleNamespace(
        lifecycle_status="available",
        artifact_type="palm_static_driver",
        locations=[{"kind": "remote_directory", "path": "/remote/palmpy/run"}],
    )
    monkeypatch.setattr(
        "agent.tools.palm.tools.get_artifact",
        lambda *args, **kwargs: artifact,
    )

    with pytest.raises(ValueError, match="必须登记远程文件"):
        _remote_artifact_inputs(
            "project_test",
            "conversation_test",
            "simulation_test",
            ["artifact_static"],
            required_types={"palm_static_driver"},
        )


def test_palm_rrtmg_namelist_stages_both_lookup_tables(tmp_path):
    """选择 RRTMG 时必须在启动前准备长波和短波查找表。"""
    namelist = tmp_path / "palm_p3d"
    namelist.write_text(
        "&radiation_parameters\n radiation_scheme = 'rrtmg',\n/\n",
        encoding="utf-8",
    )
    executor = _RemoteInputExecutor()

    result = _stage_palm_auxiliary_inputs(
        executor,
        namelist,
        {
            "rrtmg_lw_path": "/shared/RRTMG_LW",
            "rrtmg_sw_path": "/shared/RRTMG_SW",
        },
        "/palm/JOBS/swrun_1/INPUT",
        "swrun_1",
    )

    assert result["passed"] is True
    assert result["files"] == {
        "rrtmg_lw": "/palm/JOBS/swrun_1/INPUT/swrun_1_rlw",
        "rrtmg_sw": "/palm/JOBS/swrun_1/INPUT/swrun_1_rsw",
    }


def test_palm_progress_parser_reads_run_control_clock():
    """PALM RUN_CONTROL 表格中的模式时间应转换为秒数。"""
    assert _parse_palm_model_seconds(
        "0 18039 003:00:00.13 0.5700A 12.6282"
    ) == 10800.13
    assert _parse_palm_model_seconds("Time: 5400.0") == 5400.0
    assert _parse_palm_model_seconds("header only") is None


def test_palm_namelist_contract_is_parsed_before_remote_launch(tmp_path):
    """PALM 启动前应可靠读取网格和时间契约。"""
    namelist = tmp_path / "palm_p3d"
    namelist.write_text(
        """
&initialization_parameters
 nx = 219,
 ny = 219,
 nz = 30,
 dx = 10.0,
 dy = 10.0,
 dz = 10.0,
/
&runtime_parameters
 end_time = 10800.0,
/
""",
        encoding="utf-8",
    )

    assert _read_palm_namelist_contract(namelist) == {
        "nx": 219,
        "ny": 219,
        "nz": 30,
        "dx": 10.0,
        "dy": 10.0,
        "dz": 10.0,
        "psolver": "",
        "end_time": 10800.0,
    }


def test_palm_launch_command_uses_config_home():
    """palmrun 必须使用 user_config 中的 palm.home 查找 .palm.config.*。"""
    command = _build_palm_launch_command(
        palm_run_dir="/home/user/palm/JOBS/swrun_1",
        palm_home="/home/user/palm",
        palmrun_path="/opt/palm/bin/palmrun",
        run_id="swrun_1",
        palm_config_identifier="default",
        palm_activation="d3#",
        mpi_ranks=8,
        log_path="/home/user/palm/JOBS/swrun_1/MONITORING/wpagent_palmrun.log",
    )

    assert "cd /home/user/palm/JOBS/swrun_1 &&" in command
    assert "HOME=/home/user/palm" in command
    assert "PALM_HOME=/home/user/palm" in command
    assert "-c default" in command
    assert "-X 8 -T 8" in command
    assert "-Y " not in command


def test_wrf4palm_grid_defaults_follow_palm_index_convention():
    """WRF4PALM 点数默认应比 PALM 最大索引多 1。"""
    values = _build_vars_dict({
        "palm_nx": 219,
        "palm_ny": 199,
    })

    assert values["wrf4palm_nx"] == "220"
    assert values["wrf4palm_ny"] == "200"
    assert values["data_output"].startswith("'u'")


def test_palm_template_uses_remote_compatible_runtime_output_syntax(tmp_path):
    """PALM 运行模板不能重新注入远程 25.10 会拒绝的旧参数。"""
    values = _build_vars_dict({
        "palm_nx": 79,
        "palm_ny": 79,
        "palm_nz": 60,
        "palm_dx_m": 50,
        "palm_dy_m": 50,
        "palm_dz_m": 10,
        "origin_date_time": "2026-05-22 12:00:00 +00",
        "end_time": 10800,
        "output_dt": 600,
        "data_output_pr": "u,v,w",
        "data_output": "u,u_av,v,v_av,w,w_av,theta,theta_av",
    })
    namelist = tmp_path / "palm_p3d"
    content = _render_template(_FALLBACK_PALM, values)
    namelist.write_text(content, encoding="utf-8")

    assert "do3d_at_begin" not in content
    assert "do2d_at_begin" not in content
    assert "data_output_pr        = 'u', 'v', 'w'," in content
    assert "data_output           = 'u', 'u_av'" in content
    assert _validate_palm_namelist_file(namelist) == []


def test_palm_namelist_validation_rejects_remote_rejected_keys(tmp_path):
    """校验阶段应在提交前拦截当前远程 PALM 会拒绝的参数。"""
    namelist = tmp_path / "palm_p3d"
    namelist.write_text(
        """
&initialization_parameters
 nx = 79,
 ny = 79,
 nz = 60,
 dx = 50.0,
 dy = 50.0,
 dz = 10.0,
/
&runtime_parameters
 end_time = 10800.0,
 do3d_at_begin = .T.,
/
""",
        encoding="utf-8",
    )

    errors = _validate_palm_namelist_file(namelist)

    assert any("do3d_at_begin" in error for error in errors)


def test_palm_namelist_validation_rejects_unquoted_output_arrays(tmp_path):
    """PALM 输出变量数组缺引号时应在提交远程运行前失败。"""
    namelist = tmp_path / "palm_p3d"
    namelist.write_text(
        """
&initialization_parameters
 nx = 79,
 ny = 79,
 nz = 60,
 dx = 50.0,
 dy = 50.0,
 dz = 10.0,
/
&runtime_parameters
 end_time = 10800.0,
 data_output_pr = u,v,w,
 dt_data_output = 600.0,
/
""",
        encoding="utf-8",
    )

    errors = _validate_palm_namelist_file(namelist)

    assert any("data_output_pr" in error and "缺少引号" in error for error in errors)
    assert not any("dt_data_output" in error and "不可用参数" in error for error in errors)


def test_wrf4palm_input_auto_selects_only_innermost_domain():
    """auto 应选择编号最大的单一 WRF 域，不能混用不同网格。"""
    files = [
        "wrfout_d01_2026-05-22_12:00:00",
        "wrfout_d03_2026-05-22_12:00:00",
        "wrfout_d04_2026-05-22_12:00:00",
        "notes.txt",
    ]

    assert _choose_wrf_domain(files, "auto") == "d04"
    assert _choose_wrf_domain(files, "d03") == "d03"
    assert _wrf_domain_from_name(files[0]) == "d01"


def test_wrf4palm_input_rejects_unavailable_domain():
    """显式请求不存在的域时应在数据复制前失败。"""
    import pytest

    with pytest.raises(ValueError, match="可用域为"):
        _choose_wrf_domain(
            ["wrfout_d01_2026-05-22_12:00:00"],
            "d04",
        )


def test_wrf4palm_time_contract_requires_every_interpolation_time(tmp_path):
    """WRF 输入缺少中间时次时应在昂贵插值开始前失败。"""
    config = tmp_path / "wrf4palm.ini"
    config.write_text(
        """
[wrf]
start_year = 2026,
start_month = 5,
start_day = 22,
start_hour = 12,
end_year = 2026,
end_month = 5,
end_day = 22,
end_hour = 15,
dynamic_ts = 3600,
""",
        encoding="utf-8",
    )

    result = _verify_wrf4palm_time_contract(
        _WrfTimeExecutor([
            "2026-05-22_12:00:00",
            "2026-05-22_13:00:00",
            "2026-05-22_15:00:00",
        ]),
        config,
        "/run/wrf_output",
    )

    assert result["passed"] is False
    assert result["missing_times"] == ["2026-05-22_14:00:00"]


def test_wrf4palm_vertical_accepts_palm_dz_m():
    """WRF4PALM 应接受 palm_dz_m 并渲染进 wrf4palm.ini 的 [domain] dz。"""
    values = _build_vars_dict({
        "palm_nx": 49,
        "palm_ny": 49,
        "palm_nz": 30,
        "palm_dx_m": 20,
        "palm_dy_m": 20,
        "palm_dz_m": 20,
        "center_lat": 30.461221,
        "center_lon": 104.032826,
        "palm_z_origin": 458.0,
    })
    content = _render_template(_FALLBACK_WRF4PALM, values)
    assert "dz        = 20.0," in content
    assert "nz        = 30," in content


def test_wrf4palm_vertical_derives_nz_from_zmax():
    """给定 palm_dz_m + palm_zmax 时自动推导 palm_nz，域顶 = nz × dz。"""
    warnings: list[str] = []
    params = _derive_wrf4palm_vertical(
        {"palm_dz_m": 20, "palm_zmax": 600}, warnings
    )
    assert params["palm_nz"] == 30
    assert warnings


def test_wrf4palm_vertical_grows_nz_when_zmax_exceeds():
    """显式 nz 的均匀域顶低于 palm_zmax 时自动调大 nz 并告警。"""
    warnings: list[str] = []
    params = _derive_wrf4palm_vertical(
        {"palm_dz_m": 10, "palm_zmax": 600, "palm_nz": 30}, warnings
    )
    assert params["palm_nz"] == 60
    assert any("调至 60" in item for item in warnings)


def test_wrf4palm_vertical_default_compat():
    """不传垂直参数时保持默认行为，不改变原有 params。"""
    warnings: list[str] = []
    params = _derive_wrf4palm_vertical({"palm_nx": 49, "palm_ny": 49}, warnings)
    assert "palm_nz" not in params
    assert "palm_dz_m" not in params
    assert warnings == []
