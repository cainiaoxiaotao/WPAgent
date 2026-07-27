"""Tests for location-aware PALMPY GIS projection and validation."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_bounds
from rasterio.warp import transform_bounds

from app.functions.provider_palm_prep import (
    clip_raster,
    project_lonlat,
    reproject_vector,
    utm_epsg_for_lonlat,
    validate_palmpy_spatial_inputs,
)


def _write_raster(
    path: Path,
    *,
    crs: str,
    bounds: tuple[float, float, float, float],
    width: int = 120,
    height: int = 120,
) -> None:
    """Write a small georeferenced raster for projection tests."""
    transform = from_bounds(*bounds, width=width, height=height)
    data = np.arange(width * height, dtype=np.float32).reshape(height, width)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        width=width,
        height=height,
        count=1,
        dtype="float32",
        crs=crs,
        transform=transform,
        nodata=-9999.0,
    ) as dataset:
        dataset.write(data, 1)


def _write_palmpy_config(
    path: Path,
    *,
    epsg: int,
    xmin: float,
    ymin: float,
    xlen: float = 1000.0,
    ylen: float = 1000.0,
) -> None:
    """Write the PALMPY sections required by spatial validation."""
    path.write_text(
        (
            "[paths]\n"
            f"input_crs_epsg = {epsg}\n\n"
            "[domain_0]\n"
            f"xmin = {xmin}\n"
            f"ymin = {ymin}\n"
            f"xlen = {xlen}\n"
            f"ylen = {ylen}\n"
            "xres = 10\n"
            "yres = 10\n"
            "doterrain = True\n"
            "dolandcover = False\n"
            "dobuildings_2d = False\n"
            "dobuildings_3d = False\n"
        ),
        encoding="utf-8",
    )


def _write_building_geojson(path: Path) -> None:
    """Write a tiny building polygon for vector format tests."""
    path.write_text(
        (
            '{"type":"FeatureCollection","features":[{"type":"Feature",'
            '"properties":{"height":12},'
            '"geometry":{"type":"Polygon","coordinates":[[[104.309,30.539],'
            '[104.311,30.539],[104.311,30.541],[104.309,30.541],'
            '[104.309,30.539]]]}}]}'
        ),
        encoding="utf-8",
    )


def test_utm_epsg_depends_on_location():
    """Chengdu and Beijing must not share one hard-coded UTM zone."""
    assert utm_epsg_for_lonlat(104.31, 30.54) == 32648
    assert utm_epsg_for_lonlat(116.40, 39.90) == 32650
    assert utm_epsg_for_lonlat(151.21, -33.87) == 32756


def test_clip_raster_reprojects_web_mercator_to_local_utm(tmp_path):
    """Raster output must really change from EPSG:3857 to Chengdu UTM."""
    bbox = (104.29, 30.52, 104.33, 30.56)
    mercator_bounds = transform_bounds("EPSG:4326", "EPSG:3857", *bbox)
    source = tmp_path / "source_3857.tif"
    _write_raster(source, crs="EPSG:3857", bounds=mercator_bounds)

    result = clip_raster(
        str(source),
        str(tmp_path / "output"),
        ",".join(str(value) for value in bbox),
        target_crs="auto_utm",
        resampling="bilinear",
    )

    assert result.status == "succeeded"
    assert result.data["target_crs"] == "EPSG:32648"
    with rasterio.open(result.data["output"]) as dataset:
        assert dataset.crs.to_epsg() == 32648
        assert dataset.width > 0
        assert dataset.height > 0
        assert dataset.bounds.left < dataset.bounds.right
        assert dataset.bounds.bottom < dataset.bounds.top


def test_palmpy_spatial_validation_accepts_matching_projected_raster(tmp_path):
    """A projected raster covering the whole PALM domain must pass."""
    center_x, center_y = project_lonlat(104.31, 30.54, "EPSG:32648")
    xmin = center_x - 500.0
    ymin = center_y - 500.0
    config = tmp_path / "palmpy.ini"
    _write_palmpy_config(config, epsg=32648, xmin=xmin, ymin=ymin)
    terrain = tmp_path / "terrain_32648.tif"
    _write_raster(
        terrain,
        crs="EPSG:32648",
        bounds=(xmin - 20, ymin - 20, xmin + 1020, ymin + 1020),
    )

    report = validate_palmpy_spatial_inputs(
        str(config),
        {"terrain": str(terrain)},
        expected_grid={"nx": 99, "ny": 99, "dx": 10, "dy": 10},
    )

    assert report["passed"] is True
    assert report["errors"] == []
    assert report["inputs"]["terrain"]["crs"] == "EPSG:32648"


def test_palmpy_spatial_validation_rejects_wrong_crs(tmp_path):
    """Matching file names cannot hide a CRS mismatch."""
    center_x, center_y = project_lonlat(104.31, 30.54, "EPSG:32648")
    config = tmp_path / "palmpy.ini"
    _write_palmpy_config(
        config,
        epsg=32648,
        xmin=center_x - 500.0,
        ymin=center_y - 500.0,
    )
    terrain = tmp_path / "terrain_3857.tif"
    _write_raster(
        terrain,
        crs="EPSG:3857",
        bounds=(11609509.0, 3570568.0, 11613962.0, 3575737.0),
    )

    report = validate_palmpy_spatial_inputs(
        str(config),
        {"terrain": str(terrain)},
        expected_grid={"nx": 99, "ny": 99, "dx": 10, "dy": 10},
    )

    assert report["passed"] is False
    assert any("CRS=" in error and "不一致" in error for error in report["errors"])


def test_reproject_vector_can_write_palmpy_shapefile(tmp_path):
    """PALMPY building input can be created as a real shapefile bundle."""
    source = tmp_path / "building.geojson"
    _write_building_geojson(source)

    result = reproject_vector(
        str(source),
        str(tmp_path / "out"),
        target_crs="auto_utm",
        output_format="shapefile",
    )

    assert result.status == "succeeded"
    assert result.data["output"].endswith(".shp")
    output = Path(result.data["output"])
    assert output.is_file()
    assert output.with_suffix(".dbf").is_file()
    assert output.with_suffix(".shx").is_file()
    assert output.with_suffix(".prj").is_file()


def test_palmpy_spatial_validation_rejects_building_geojson(tmp_path):
    """PALMPY validation must reject building GeoJSON before remote execution."""
    center_x, center_y = project_lonlat(104.31, 30.54, "EPSG:32648")
    config = tmp_path / "palmpy.ini"
    _write_palmpy_config(
        config,
        epsg=32648,
        xmin=center_x - 500.0,
        ymin=center_y - 500.0,
    )
    content = config.read_text(encoding="utf-8")
    content = content.replace("dobuildings_2d = False", "dobuildings_2d = True")
    config.write_text(content, encoding="utf-8")
    building = tmp_path / "buildings.geojson"
    _write_building_geojson(building)

    report = validate_palmpy_spatial_inputs(
        str(config),
        {"buildings": str(building)},
        expected_grid={"nx": 99, "ny": 99, "dx": 10, "dy": 10},
    )

    assert report["passed"] is False
    assert any(".shp" in error for error in report["errors"])
