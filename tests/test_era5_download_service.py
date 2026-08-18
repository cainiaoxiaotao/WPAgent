"""ERA5 下载变量与缓存完整性测试。"""

from __future__ import annotations

import json

from app.functions import era5_download_service as service


# 确保 WRF 所需的土壤层和积雪变量不会在后续重构中再次丢失。
def test_era5_2d_variables_cover_wrf_surface_inputs():
    required = {
        "10m_u_component_of_wind",
        "10m_v_component_of_wind",
        "2m_temperature",
        "mean_sea_level_pressure",
        "sea_surface_temperature",
        "skin_temperature",
        "snow_albedo",
        "snow_depth",
        "snowfall",
        "soil_temperature_level_1",
        "soil_temperature_level_2",
        "soil_temperature_level_3",
        "soil_temperature_level_4",
        "soil_type",
        "surface_pressure",
        "total_precipitation",
        "volumetric_soil_water_layer_1",
        "volumetric_soil_water_layer_2",
        "volumetric_soil_water_layer_3",
        "volumetric_soil_water_layer_4",
    }

    assert set(service.ERA5_2D_VARIABLES) == required


# 确保生成的后台脚本能够编译，并实际携带完整变量和原子下载逻辑。
def test_generated_era5_script_contains_verified_atomic_download():
    script = service._SCRIPT_TEMPLATE.safe_substitute(
        job_dir="job",
        output_dir="output",
        progress_log_path_json="null",
        days_json='[["2026", "07", "15"]]',
        area_cds_json="[45, 85, 15, 125]",
        vars_2d_json=json.dumps(service.ERA5_2D_VARIABLES),
        vars_3d_json=json.dumps(service.ERA5_3D_VARIABLES),
        pressure_levels_json=json.dumps(service.ERA5_PRESSURE_LEVELS),
        hours_json=json.dumps(service.ERA5_HOURS),
        manifest_version=str(service._DOWNLOAD_MANIFEST_VERSION),
    )

    compile(script, "generated_era5_download.py", "exec")
    assert "soil_temperature_level_4" in script
    assert "volumetric_soil_water_layer_4" in script
    assert "retrieve_atomic" in script


# 确保仅有文件名不足以命中缓存，下载清单和实际文件大小必须同时匹配。
def test_existing_era5_day_requires_matching_2d_manifest(tmp_path):
    date_key = "20260715"
    area = [45, 85, 15, 125]
    file_2d = tmp_path / f"2d_{date_key}_1.grib"
    file_3d = tmp_path / f"3d_{date_key}_1.grib"
    file_2d.write_bytes(b"complete-2d")
    file_3d.write_bytes(b"complete-3d")
    days = [["2026", "07", "15"]]

    assert service._check_existing_files(str(tmp_path), days, area) == set()

    manifest = {
        "schema_version": service._DOWNLOAD_MANIFEST_VERSION,
        "dataset": "reanalysis-era5-single-levels",
        "variables": service.ERA5_2D_VARIABLES,
        "pressure_levels": [],
        "hours": service.ERA5_HOURS,
        "date": date_key,
        "area": area,
        "file_size": file_2d.stat().st_size,
    }
    (tmp_path / f"{file_2d.name}.manifest.json").write_text(
        json.dumps(manifest),
        encoding="utf-8",
    )

    expected = {("2026", "07", "15")}
    assert service._check_existing_files(str(tmp_path), days, area) == expected

    file_2d.write_bytes(b"truncated")
    assert service._check_existing_files(str(tmp_path), days, area) == set()
