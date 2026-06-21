"""provider_palm_prep — PALM 模拟前数据准备 (本地下载/后处理/远程上传)。

数据流:
  下载(本地) → 后处理(本地,可选) → 上传(本地→远程) → PALMPY(远程)

所有下载和后处理函数均为纯本地操作，只有 upload 需要 SSH 连接。
"""

from __future__ import annotations

import json
import math
import shutil
import tarfile
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import requests

from agent.events import emit
from app.core.result import ServiceResult


# ── 公用辅助 ────────────────────────────────────────────────────────────


def _read_config() -> dict:
    """读取 user_config.yaml。"""
    cfg_path = Path(__file__).resolve().parent.parent.parent / "config" / "user_config.yaml"
    try:
        import yaml
        return yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    except ImportError:
        return json.loads(cfg_path.read_text(encoding="utf-8"))


def _get_palm_prep_dirs() -> dict:
    """从配置读取 palmpy_input_dir_local / remote。"""
    cfg = _read_config()
    data_cfg = cfg.get("data", {})
    return {
        "local": (data_cfg.get("palmpy_input_dir_local") or "").strip(),
        "remote": (data_cfg.get("palmpy_input_dir_remote") or "").strip(),
    }


def _parse_bbox(raw: str) -> tuple[float, float, float, float]:
    """解析 "min_lon,min_lat,max_lon,max_lat" → (min_lon, min_lat, max_lon, max_lat)。"""
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) != 4:
        raise ValueError("bbox 需要 4 个值: min_lon,min_lat,max_lon,max_lat")
    min_lon, min_lat, max_lon, max_lat = [float(p) for p in parts]
    if max_lon <= min_lon or max_lat <= min_lat:
        raise ValueError("bbox 不合法，确认 max > min")
    return min_lon, min_lat, max_lon, max_lat


# ── 1. 下载 SRTM DEM ──────────────────────────────────────────────────


DEM_SOURCE_URL = "https://s3.amazonaws.com/elevation-tiles-prod"


def _resolve_zoom(resolution: str) -> int:
    r = resolution.strip().lower()
    mapping = {"30m": 13, "1arcsec": 13, "srtmgl1": 13, "90m": 11, "3arcsec": 11, "srtmgl3": 11}
    if r not in mapping:
        raise ValueError(f"不支持的 DEM 分辨率: {resolution}，仅支持 30m/90m")
    return mapping[r]


def _lonlat_to_tile(lon: float, lat: float, zoom: int) -> tuple[float, float]:
    lat = max(min(lat, 85.05112878), -85.05112878)
    n = 2 ** zoom
    xtile = (lon + 180.0) / 360.0 * n
    lat_rad = math.radians(lat)
    ytile = (1.0 - math.asinh(math.tan(lat_rad)) / math.pi) / 2.0 * n
    return xtile, ytile


def _build_tile_list(bbox: tuple[float, float, float, float], zoom: int) -> list[tuple[int, int]]:
    min_lon, min_lat, max_lon, max_lat = bbox
    min_x, max_y = _lonlat_to_tile(min_lon, min_lat, zoom)
    max_x, min_y = _lonlat_to_tile(max_lon, max_lat, zoom)
    x0 = max(0, int(math.floor(min_x)))
    x1 = max(0, int(math.floor(max_x - 1e-9)))
    y0 = max(0, int(math.floor(min_y)))
    y1 = max(0, int(math.floor(max_y - 1e-9)))
    tiles: list[tuple[int, int]] = []
    for x in range(x0, x1 + 1):
        for y in range(y0, y1 + 1):
            tiles.append((x, y))
    return tiles


def _download_tile(session: requests.Session, url: str, target: Path,
                   timeout: int, max_retries: int, retry_delay: int) -> None:
    last_err = None
    for attempt in range(1, max_retries + 1):
        try:
            resp = session.get(url, timeout=timeout)
            resp.raise_for_status()
            target.write_bytes(resp.content)
            return
        except requests.RequestException as e:
            last_err = e
            if attempt >= max_retries:
                break
            time.sleep(retry_delay * attempt)
    raise RuntimeError(f"瓦片下载失败({max_retries}次): {url}: {last_err}")


def download_dem_srtm(bbox: str, output_dir: str, resolution: str = "30m") -> ServiceResult:
    """从 AWS Terrain Tiles 下载 SRTM DEM，合并后输出 GeoTIFF。"""
    try:
        parsed_bbox = _parse_bbox(bbox)
        zoom = _resolve_zoom(resolution)
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        dem_path = out / "dem.tif"
        meta_path = out / "dem_metadata.json"

        import rasterio
        from rasterio.merge import merge as rio_merge
        from rasterio.transform import array_bounds
        from rasterio.warp import transform_bounds

        tile_pairs = _build_tile_list(parsed_bbox, zoom)
        if not tile_pairs:
            return ServiceResult.failed(message="当前范围没有匹配到 Terrain Tiles 瓦片")

        session = requests.Session()
        session.trust_env = False
        temp_root = out / "_tile_cache"
        temp_root.mkdir(parents=True, exist_ok=True)
        temp_dir = temp_root / f"srtm_{uuid4().hex[:8]}"
        temp_dir.mkdir(parents=True, exist_ok=True)
        temp_files: list[Path] = []

        try:
            for idx, (x, y) in enumerate(tile_pairs, 1):
                tile_url = f"{DEM_SOURCE_URL}/geotiff/{zoom}/{x}/{y}.tif"
                tile_path = temp_dir / f"{zoom}_{x}_{y}.tif"
                _download_tile(session, tile_url, tile_path, timeout=180, max_retries=4, retry_delay=3)
                temp_files.append(tile_path)

            datasets = [rasterio.open(p) for p in temp_files]
            try:
                src_crs = datasets[0].crs
                crop_bounds = transform_bounds("EPSG:4326", src_crs, *parsed_bbox, densify_pts=21)
                mosaic, transform = rio_merge(
                    datasets, bounds=crop_bounds, nodata=-9999.0, dtype="float32"
                )
                if mosaic.size == 0:
                    return ServiceResult.failed(message="DEM 拼接结果为空")
                h, w = mosaic.shape[1], mosaic.shape[2]
                out_bounds = array_bounds(h, w, transform)
                profile = datasets[0].profile.copy()
                profile.update(driver="GTiff", height=h, width=w, transform=transform,
                               count=mosaic.shape[0], compress="deflate", nodata=-9999.0)
                # 删除已有文件（防权限错误）
                if dem_path.exists():
                    dem_path.unlink()
                with rasterio.open(dem_path, "w", **profile) as dst:
                    dst.write(mosaic)
            finally:
                for ds in datasets:
                    ds.close()
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)

        # 元数据
        min_lon, min_lat, max_lon, max_lat = parsed_bbox
        meta = {
            "downloaded_at": datetime.now().isoformat(timespec="seconds"),
            "source": "AWS Terrain Tiles",
            "source_url": DEM_SOURCE_URL,
            "bbox": {"min_lon": min_lon, "min_lat": min_lat, "max_lon": max_lon, "max_lat": max_lat},
            "resolution": resolution,
            "tile_zoom": zoom,
            "tile_count": len(tile_pairs),
            "output_file": str(dem_path),
            "output_bounds": {"left": out_bounds[0], "bottom": out_bounds[1],
                              "right": out_bounds[2], "top": out_bounds[3]},
            "file_size_bytes": dem_path.stat().st_size,
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        return ServiceResult.succeeded(
            message=f"SRTM DEM 下载完成: {len(tile_pairs)} 瓦片",
            data={"output": str(dem_path), "metadata": str(meta_path), "tile_count": len(tile_pairs),
                  "tile_zoom": zoom, "file_size": dem_path.stat().st_size},
        )
    except ImportError as e:
        return ServiceResult.failed(message=f"缺少依赖库: {e}，请执行 pip install rasterio requests")
    except Exception as e:
        return ServiceResult.failed(message=f"DEM 下载失败: {e}")


# ── 2. 下载 ESRI Landuse ──────────────────────────────────────────────


LANDUSE_SOURCE_URL = "https://ic.imagery1.arcgis.com/arcgis/rest/services/Sentinel2_10m_LandCover/ImageServer"


def download_landuse_esri(bbox: str, output_dir: str, year: int = 2024) -> ServiceResult:
    """从 ESRI ArcGIS ImageServer 下载 Sentinel-2 10m 土地覆盖 GeoTIFF。"""
    try:
        parsed_bbox = _parse_bbox(bbox)
        if year < 2017 or year > 2024:
            return ServiceResult.failed(message=f"ESRI Landuse 仅支持 2017-2024 年, 当前: {year}")

        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        landuse_path = out / "landuse.tif"
        meta_path = out / "landuse_metadata.json"

        # 计算输出尺寸 (Web Mercator)
        from rasterio.warp import transform_bounds
        merc_bounds = transform_bounds("EPSG:4326", "EPSG:3857", *parsed_bbox, densify_pts=21)
        width_m = abs(merc_bounds[2] - merc_bounds[0])
        height_m = abs(merc_bounds[3] - merc_bounds[1])
        pixel_size_m = 10.0
        width = max(1, int(math.ceil(width_m / pixel_size_m)))
        height = max(1, int(math.ceil(height_m / pixel_size_m)))
        max_size = 10000
        if width > max_size or height > max_size:
            scale = max(width / max_size, height / max_size)
            width = max(1, int(math.ceil(width / scale)))
            height = max(1, int(math.ceil(height / scale)))

        # 构建时间范围
        start = datetime(year, 1, 1, tzinfo=timezone.utc)
        end = datetime(year, 12, 31, 23, 59, 59, tzinfo=timezone.utc)
        time_range = f"{int(start.timestamp() * 1000)},{int(end.timestamp() * 1000)}"

        params = {
            "f": "image",
            "bbox": ",".join(str(v) for v in parsed_bbox),
            "bboxSR": "4326",
            "imageSR": "4326",
            "size": f"{width},{height}",
            "format": "tiff",
            "pixelType": "U8",
            "interpolation": "RSP_NearestNeighbor",
            "time": time_range,
            "renderingRule": json.dumps({"rasterFunction": "None"}, separators=(",", ":")),
        }

        session = requests.Session()
        session.trust_env = False
        url = f"{LANDUSE_SOURCE_URL}/exportImage"
        last_err = None
        for attempt in range(1, 5):
            try:
                resp = session.get(url, params=params, timeout=180)
                resp.raise_for_status()
                if not resp.content:
                    raise RuntimeError("ESRI Landuse 返回空内容")
                landuse_path.write_bytes(resp.content)
                break
            except (requests.RequestException, RuntimeError) as e:
                last_err = e
                if attempt >= 4:
                    raise RuntimeError(f"ESRI Landuse 请求失败({4}次): {last_err}")
                time.sleep(3 * attempt)
        else:
            raise RuntimeError(f"ESRI Landuse 请求失败: {last_err}")

        min_lon, min_lat, max_lon, max_lat = parsed_bbox
        meta = {
            "downloaded_at": datetime.now().isoformat(timespec="seconds"),
            "source": "ESRI Sentinel-2 LandCover",
            "source_url": LANDUSE_SOURCE_URL,
            "bbox": {"min_lon": min_lon, "min_lat": min_lat, "max_lon": max_lon, "max_lat": max_lat},
            "year": year,
            "pixel_size_m": pixel_size_m,
            "output_file": str(landuse_path),
            "file_size_bytes": landuse_path.stat().st_size,
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        return ServiceResult.succeeded(
            message=f"ESRI Landuse 下载完成 ({year})",
            data={"output": str(landuse_path), "metadata": str(meta_path), "year": year,
                  "size": [width, height], "file_size": landuse_path.stat().st_size},
        )
    except ImportError as e:
        return ServiceResult.failed(message=f"缺少依赖库: {e}，请执行 pip install rasterio requests")
    except Exception as e:
        return ServiceResult.failed(message=f"Landuse 下载失败: {e}")


# ── 3. 下载 OSM Buildings ────────────────────────────────────────────


BUILDING_SOURCE_URL = "https://overpass-api.de/api/interpreter"


def download_building_osm(bbox: str, output_dir: str) -> ServiceResult:
    """从 Overpass API 下载 OSM 建筑物矢量数据。"""
    try:
        parsed = _parse_bbox(bbox)
        min_lon, min_lat, max_lon, max_lat = parsed
        # Overpass 使用 south,west,north,east
        south, west, north, east = min_lat, min_lon, max_lat, max_lon

        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        geojson_path = out / "buildings.geojson"
        meta_path = out / "buildings_metadata.json"

        query = (
            "[out:json][timeout:180];\n"
            "(\n"
            f'  way["building"]({south},{west},{north},{east});\n'
            f'  relation["building"]({south},{west},{north},{east});\n'
            ");\n"
            "out body geom;"
        )

        session = requests.Session()
        session.trust_env = False
        last_err = None
        payload = None
        for attempt in range(1, 5):
            try:
                resp = session.post(
                    BUILDING_SOURCE_URL,
                    data={"data": query},
                    headers={"Accept": "application/json", "User-Agent": "wpagent/3.0"},
                    timeout=180,
                )
                resp.raise_for_status()
                payload = resp.json()
                break
            except requests.RequestException as e:
                last_err = e
                if attempt >= 4:
                    raise RuntimeError(f"Overpass API 请求失败({4}次): {last_err}")
                time.sleep(3 * attempt)

        if payload is None:
            raise RuntimeError("Overpass API 无返回")

        # 转换为 GeoJSON
        features: list[dict] = []
        for element in payload.get("elements", []):
            geometry = element.get("geometry") or []
            if not geometry:
                continue
            coords = [[pt["lon"], pt["lat"]] for pt in geometry if "lon" in pt and "lat" in pt]
            if len(coords) < 2:
                continue
            if len(coords) >= 4 and coords[0] == coords[-1]:
                geom_type = "Polygon"
                geom_coords: list = [coords]
            else:
                geom_type = "LineString"
                geom_coords = coords
            features.append({
                "type": "Feature",
                "geometry": {"type": geom_type, "coordinates": geom_coords},
                "properties": {
                    "osm_id": element.get("id"),
                    "osm_type": element.get("type"),
                    **(element.get("tags") or {}),
                },
            })

        geojson = {"type": "FeatureCollection", "features": features}
        geojson_path.write_text(json.dumps(geojson, ensure_ascii=False), encoding="utf-8")

        meta = {
            "downloaded_at": datetime.now().isoformat(timespec="seconds"),
            "source": "Overpass API",
            "source_url": BUILDING_SOURCE_URL,
            "bbox": {"min_lon": min_lon, "min_lat": min_lat, "max_lon": max_lon, "max_lat": max_lat},
            "feature_count": len(features),
            "output_file": str(geojson_path),
            "file_size_bytes": geojson_path.stat().st_size,
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        return ServiceResult.succeeded(
            message=f"OSM Buildings 下载完成: {len(features)} 个要素",
            data={"output": str(geojson_path), "metadata": str(meta_path),
                  "feature_count": len(features), "file_size": geojson_path.stat().st_size},
        )
    except ImportError as e:
        return ServiceResult.failed(message=f"缺少依赖库: {e}，请执行 pip install requests")
    except Exception as e:
        return ServiceResult.failed(message=f"Buildings 下载失败: {e}")


# ── 4. 裁剪栅格 ───────────────────────────────────────────────────────


def clip_raster(input_path: str, output_dir: str, clip_bbox: str) -> ServiceResult:
    """按 bbox 裁剪栅格文件 (GeoTIFF/ASC/IMG)。"""
    try:
        import rasterio
        from rasterio.windows import from_bounds
        from rasterio.warp import transform_bounds

        src_path = Path(input_path)
        if not src_path.exists():
            return ServiceResult.failed(message=f"输入栅格不存在: {input_path}")

        parsed = _parse_bbox(clip_bbox)
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        output_path = out / "clip_raster_output.tif"
        meta_path = out / "clip_raster_metadata.json"

        with rasterio.open(src_path) as src:
            crop_bounds = transform_bounds("EPSG:4326", src.crs, *parsed, densify_pts=21)
            window = from_bounds(*crop_bounds, transform=src.transform)
            window = window.round_offsets().round_lengths()
            data = src.read(window=window)
            transform = src.window_transform(window)
            profile = src.profile.copy()
            profile.update(driver="GTiff", height=data.shape[1], width=data.shape[2], transform=transform)
            with rasterio.open(output_path, "w", **profile) as dst:
                dst.write(data)

        min_lon, min_lat, max_lon, max_lat = parsed
        meta = {
            "processed_at": datetime.now().isoformat(timespec="seconds"),
            "input": str(src_path),
            "output": str(output_path),
            "clip_bbox": {"min_lon": min_lon, "min_lat": min_lat, "max_lon": max_lon, "max_lat": max_lat},
            "file_size_bytes": output_path.stat().st_size,
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        return ServiceResult.succeeded(
            message=f"栅格裁剪完成: {output_path}",
            data={"output": str(output_path), "metadata": str(meta_path),
                  "file_size": output_path.stat().st_size},
        )
    except ImportError as e:
        return ServiceResult.failed(message=f"缺少依赖库: {e}，请执行 pip install rasterio")
    except Exception as e:
        return ServiceResult.failed(message=f"栅格裁剪失败: {e}")


# ── 5. 矢量重投影 ─────────────────────────────────────────────────────


def reproject_vector(input_path: str, output_dir: str, target_crs: str = "EPSG:4326",
                     keep_properties: bool = True) -> ServiceResult:
    """对矢量文件 (GeoJSON/Shapefile/GPKG) 执行坐标重投影。"""
    try:
        import geopandas as gpd

        src_path = Path(input_path)
        if not src_path.exists():
            return ServiceResult.failed(message=f"输入矢量文件不存在: {input_path}")
        if src_path.name.lower().endswith("_metadata.json"):
            return ServiceResult.failed(message="输入文件不能是 *metadata.json 文件")
        if src_path.suffix.lower() not in {".geojson", ".json", ".shp", ".gpkg"}:
            return ServiceResult.failed(
                message=f"不支持的文件格式: {src_path.suffix}，仅支持 .geojson/.json/.shp/.gpkg"
            )

        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        output_path = out / "reproject_vector_output.geojson"
        meta_path = out / "reproject_vector_metadata.json"

        gdf = gpd.read_file(src_path)
        if gdf.crs is None:
            gdf = gdf.set_crs("EPSG:4326")
        reprojected = gdf.to_crs(target_crs)
        if not keep_properties:
            reprojected = reprojected[["geometry"]]
        reprojected.to_file(output_path, driver="GeoJSON")

        meta = {
            "processed_at": datetime.now().isoformat(timespec="seconds"),
            "input": str(src_path),
            "output": str(output_path),
            "source_crs": str(gdf.crs),
            "target_crs": target_crs,
            "feature_count": int(len(reprojected)),
            "file_size_bytes": output_path.stat().st_size,
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        return ServiceResult.succeeded(
            message=f"矢量重投影完成: {len(reprojected)} 个要素 → {target_crs}",
            data={"output": str(output_path), "metadata": str(meta_path),
                  "feature_count": int(len(reprojected)), "target_crs": target_crs,
                  "source_crs": str(gdf.crs), "file_size": output_path.stat().st_size},
        )
    except ImportError as e:
        return ServiceResult.failed(message=f"缺少依赖库: {e}，请执行 pip install geopandas")
    except Exception as e:
        return ServiceResult.failed(message=f"矢量重投影失败: {e}")


# ── 6. 上传 PALM 数据到远程 ───────────────────────────────────────────


def _ssh_connect():
    """建立 SSH 连接（复用与 palm_tools 相同的模式）。"""
    from app.services.ssh_skill_client import get_shared_client
    cfg = _read_config()
    server_cfg = cfg.get("server", {})
    ssh_alias = server_cfg.get("ssh_alias", "wrf-server")
    exe = get_shared_client(ssh_alias)

    wrf_home = cfg.get("wrf", {}).get("home", "/home/zuofengtao/Build_WRF")
    nc_lib = f"{wrf_home}/LIBRARIES/netcdf/lib"
    mp_bin = f"{wrf_home}/LIBRARIES/mpich/bin"
    exe._env = f"export LD_LIBRARY_PATH={nc_lib}:$LD_LIBRARY_PATH && export PATH={mp_bin}:$PATH && "
    return exe


def upload_palm_data(local_dir: str, remote_dir: str) -> ServiceResult:
    """将本地 PALM 数据目录打包上传到远程服务器并解包。

    使用 tar 单连接传输整个目录树，比逐文件上传更高效。
    """
    local_path = Path(local_dir)
    if not local_path.exists():
        return ServiceResult.failed(message=f"本地目录不存在: {local_dir}")

    # 统计本地文件
    all_files = [f for f in local_path.rglob("*") if f.is_file()]
    total_size = sum(f.stat().st_size for f in all_files)
    if not all_files:
        return ServiceResult.failed(message=f"本地目录为空: {local_dir}")

    try:
        exe = _ssh_connect()
    except Exception as e:
        return ServiceResult.failed(message=f"SSH 连接失败: {e}")

    try:
        # 创建 tar 归档
        tar_fd, tar_path_str = tempfile.mkstemp(suffix=".tar.gz")
        os_close = tar_fd
        import os as _os
        _os.close(os_close)

        try:
            with tarfile.open(tar_path_str, "w:gz") as tar:
                tar.add(local_path, arcname=".")
        except Exception as e:
            Path(tar_path_str).unlink(missing_ok=True)
            return ServiceResult.failed(message=f"打包失败: {e}")

        tar_path = Path(tar_path_str)
        tar_size = tar_path.stat().st_size

        # 确保远程目录存在
        exe.execute(f"mkdir -p {remote_dir}")

        # 上传 tar
        remote_tar = f"{remote_dir}/_palm_data_{uuid4().hex[:8]}.tar.gz"
        try:
            emit("upload_start", {
                "file_count": len(all_files), "total_bytes": tar_size,
                "message": f"上传 {len(all_files)} 个文件 ({tar_size / 1024 / 1024:.1f}MB)",
            })

            def _up_progress(transferred, total):
                emit("upload_progress", {
                    "transferred": transferred, "total": total,
                    "percent": round(transferred / total * 100, 1) if total else 0,
                })

            exe.upload_file(str(tar_path), remote_tar, progress_callback=_up_progress)
            emit("upload_progress", {"transferred": tar_size, "total": tar_size, "percent": 100})
        except Exception as e:
            tar_path.unlink(missing_ok=True)
            return ServiceResult.failed(message=f"上传失败: {e}")

        # 远程解包
        ec, out, err = exe.execute(
            f"tar xzf {remote_tar} -C {remote_dir} && rm -f {remote_tar} && echo OK"
        )
        tar_path.unlink(missing_ok=True)

        if "OK" not in out:
            return ServiceResult.failed(
                message=f"远程解包失败: {err[:500] if err else out[:500]}"
            )

        # 统计远程文件
        _, remote_count_str, _ = exe.execute(f"find {remote_dir} -type f 2>/dev/null | wc -l")
        remote_count = int(remote_count_str.strip()) if remote_count_str.strip().isdigit() else 0

        return ServiceResult.succeeded(
            message=f"上传完成: {len(all_files)} 个文件 ({total_size / 1024 / 1024:.1f}MB) → {remote_dir}",
            data={
                "local_dir": str(local_path),
                "remote_dir": remote_dir,
                "files_uploaded": len(all_files),
                "total_size_bytes": total_size,
                "remote_file_count": remote_count,
                "files": [str(f.relative_to(local_path)) for f in all_files[:50]],
            },
        )
    except Exception as e:
        return ServiceResult.failed(message=f"上传失败: {e}")
