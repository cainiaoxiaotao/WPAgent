"""provider_palm_prep — PALM 模拟前数据准备 (本地下载/后处理/远程上传)。

数据流:
  下载(本地) → 后处理(本地,可选) → 上传(本地→远程) → PALMPY(远程)

所有下载和后处理函数均为纯本地操作，只有 upload 需要 SSH 连接。
"""

from __future__ import annotations

import json
import math
import shlex
import shutil
import tarfile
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


def _parse_projected_bounds(raw: str) -> tuple[float, float, float, float]:
    """解析投影坐标边界 "left,bottom,right,top"。"""
    parts = [p.strip() for p in raw.split(",") if p.strip()]
    if len(parts) != 4:
        raise ValueError("target_bounds 需要 4 个值: left,bottom,right,top")
    left, bottom, right, top = [float(p) for p in parts]
    if right <= left or top <= bottom:
        raise ValueError("target_bounds 不合法，确认 right > left 且 top > bottom")
    return left, bottom, right, top


def utm_epsg_for_lonlat(longitude: float, latitude: float) -> int:
    """Return the WGS84 UTM EPSG code appropriate for one lon/lat point."""
    lon = float(longitude)
    lat = float(latitude)
    if not -180.0 <= lon <= 180.0:
        raise ValueError(f"经度超出有效范围 [-180, 180]: {lon}")
    if not -80.0 <= lat <= 84.0:
        raise ValueError(
            f"纬度 {lat} 超出 UTM 适用范围 [-80, 84]，请显式选择本地投影。"
        )

    zone = min(60, max(1, int((lon + 180.0) // 6.0) + 1))
    if 56.0 <= lat < 64.0 and 3.0 <= lon < 12.0:
        zone = 32
    elif 72.0 <= lat < 84.0:
        if 0.0 <= lon < 9.0:
            zone = 31
        elif 9.0 <= lon < 21.0:
            zone = 33
        elif 21.0 <= lon < 33.0:
            zone = 35
        elif 33.0 <= lon < 42.0:
            zone = 37

    return (32600 if lat >= 0.0 else 32700) + zone


def resolve_target_crs(
    target_crs: str,
    *,
    center_lon: float,
    center_lat: float,
) -> str:
    """Resolve an explicit CRS or the ``auto_utm`` shorthand."""
    normalized = str(target_crs or "").strip()
    if normalized.lower() in {"auto", "auto_utm", "utm"}:
        return f"EPSG:{utm_epsg_for_lonlat(center_lon, center_lat)}"
    if not normalized:
        raise ValueError("target_crs 不能为空；PALMPY 数据建议使用 auto_utm。")

    from pyproj import CRS

    return CRS.from_user_input(normalized).to_string()


def project_lonlat(longitude: float, latitude: float, target_crs: str) -> tuple[float, float]:
    """Project one WGS84 lon/lat point into the requested CRS."""
    from pyproj import Transformer

    transformer = Transformer.from_crs("EPSG:4326", target_crs, always_xy=True)
    x, y = transformer.transform(float(longitude), float(latitude))
    return float(x), float(y)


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


def clip_raster(
    input_path: str,
    output_dir: str,
    clip_bbox: str,
    target_crs: str = "auto_utm",
    target_resolution_m: float = 0.0,
    resampling: str = "bilinear",
    target_bounds: str = "",
    target_width: int = 0,
    target_height: int = 0,
) -> ServiceResult:
    """Crop a raster by WGS84 bbox and reproject it into the target CRS.

    target_bounds + target_width/height are optional deterministic grid controls.
    They are used by PALM/PALMPY, where the raster must exactly match nx+1 by ny+1.
    """
    try:
        import rasterio
        from rasterio.enums import Resampling
        from rasterio.transform import array_bounds
        from rasterio.transform import from_bounds as transform_from_bounds
        from rasterio.windows import Window
        from rasterio.windows import from_bounds
        from rasterio.warp import calculate_default_transform, reproject, transform_bounds

        src_path = Path(input_path)
        if not src_path.exists():
            return ServiceResult.failed(message=f"输入栅格不存在: {input_path}")

        parsed = _parse_bbox(clip_bbox)
        out = Path(output_dir)
        out.mkdir(parents=True, exist_ok=True)
        output_path = out / "clip_raster_output.tif"
        meta_path = out / "clip_raster_metadata.json"

        with rasterio.open(src_path) as src:
            if src.crs is None:
                return ServiceResult.failed(message=f"输入栅格缺少 CRS: {input_path}")
            center_lon = (parsed[0] + parsed[2]) / 2.0
            center_lat = (parsed[1] + parsed[3]) / 2.0
            resolved_target_crs = resolve_target_crs(
                target_crs,
                center_lon=center_lon,
                center_lat=center_lat,
            )
            resampling_key = str(resampling or "bilinear").strip().lower()
            resampling_methods = {
                "nearest": Resampling.nearest,
                "bilinear": Resampling.bilinear,
                "cubic": Resampling.cubic,
            }
            if resampling_key not in resampling_methods:
                return ServiceResult.failed(
                    message="resampling 仅支持 nearest、bilinear 或 cubic"
                )
            if target_resolution_m < 0:
                return ServiceResult.failed(message="target_resolution_m 不能小于 0")

            fixed_grid = bool(str(target_bounds or "").strip())
            if fixed_grid:
                if int(target_width or 0) <= 0 or int(target_height or 0) <= 0:
                    return ServiceResult.failed(
                        message="使用 target_bounds 时必须同时提供 target_width 和 target_height"
                    )
                left, bottom, right, top = _parse_projected_bounds(target_bounds)
                width = int(target_width)
                height = int(target_height)
                transform = transform_from_bounds(left, bottom, right, top, width, height)
                target_source_bounds = transform_bounds(
                    resolved_target_crs,
                    src.crs,
                    left,
                    bottom,
                    right,
                    top,
                    densify_pts=21,
                )
                try:
                    from_bounds(*target_source_bounds, transform=src.transform).intersection(
                        Window(0, 0, src.width, src.height)
                    )
                except Exception:
                    return ServiceResult.failed(message="目标 PALM 网格范围与输入栅格没有交集")
            else:
                crop_bounds = transform_bounds("EPSG:4326", src.crs, *parsed, densify_pts=21)
                window = from_bounds(*crop_bounds, transform=src.transform).intersection(
                    Window(0, 0, src.width, src.height)
                )
                window = window.round_offsets().round_lengths()
                data = src.read(window=window)
                if data.size == 0 or data.shape[1] == 0 or data.shape[2] == 0:
                    return ServiceResult.failed(message="裁剪范围与输入栅格没有交集")
                source_transform = src.window_transform(window)
                source_bounds = array_bounds(data.shape[1], data.shape[2], source_transform)
                resolution = float(target_resolution_m) or None
                transform, width, height = calculate_default_transform(
                    src.crs,
                    resolved_target_crs,
                    data.shape[2],
                    data.shape[1],
                    *source_bounds,
                    resolution=resolution,
                )
            if width <= 0 or height <= 0:
                return ServiceResult.failed(message="重投影后的栅格尺寸无效")
            profile = src.profile.copy()
            profile.update(
                driver="GTiff",
                crs=resolved_target_crs,
                height=height,
                width=width,
                transform=transform,
                compress="deflate",
            )
            with rasterio.open(output_path, "w", **profile) as dst:
                for band_index in range(1, src.count + 1):
                    if fixed_grid:
                        reproject(
                            source=rasterio.band(src, band_index),
                            destination=rasterio.band(dst, band_index),
                            src_transform=src.transform,
                            src_crs=src.crs,
                            src_nodata=src.nodata,
                            dst_transform=transform,
                            dst_crs=resolved_target_crs,
                            dst_nodata=src.nodata,
                            resampling=resampling_methods[resampling_key],
                        )
                    else:
                        reproject(
                            source=data[band_index - 1],
                            destination=rasterio.band(dst, band_index),
                            src_transform=source_transform,
                            src_crs=src.crs,
                            src_nodata=src.nodata,
                            dst_transform=transform,
                            dst_crs=resolved_target_crs,
                            dst_nodata=src.nodata,
                            resampling=resampling_methods[resampling_key],
                        )
            output_bounds = array_bounds(height, width, transform)
            source_crs = str(src.crs)

        min_lon, min_lat, max_lon, max_lat = parsed
        meta = {
            "processed_at": datetime.now().isoformat(timespec="seconds"),
            "input": str(src_path),
            "output": str(output_path),
            "source_crs": source_crs,
            "target_crs": resolved_target_crs,
            "clip_bbox": {"min_lon": min_lon, "min_lat": min_lat, "max_lon": max_lon, "max_lat": max_lat},
            "target_bounds": target_bounds or "",
            "fixed_grid": fixed_grid,
            "output_bounds": {
                "left": output_bounds[0],
                "bottom": output_bounds[1],
                "right": output_bounds[2],
                "top": output_bounds[3],
            },
            "width": width,
            "height": height,
            "resolution": [abs(transform.a), abs(transform.e)],
            "resampling": resampling_key,
            "file_size_bytes": output_path.stat().st_size,
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        return ServiceResult.succeeded(
            message=f"栅格裁剪并重投影完成: {output_path} → {resolved_target_crs}",
            data={"output": str(output_path), "metadata": str(meta_path),
                  "file_size": output_path.stat().st_size,
                  "source_crs": source_crs, "target_crs": resolved_target_crs,
                  "width": width, "height": height,
                  "resolution": [abs(transform.a), abs(transform.e)],
                  "fixed_grid": fixed_grid},
        )
    except ImportError as e:
        return ServiceResult.failed(message=f"缺少依赖库: {e}，请执行 pip install rasterio")
    except Exception as e:
        return ServiceResult.failed(message=f"栅格裁剪失败: {e}")


# ── 5. 矢量重投影 ─────────────────────────────────────────────────────


def reproject_vector(input_path: str, output_dir: str, target_crs: str = "auto_utm",
                     keep_properties: bool = True,
                     output_format: str = "geojson") -> ServiceResult:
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
        normalized_format = str(output_format or "geojson").strip().lower()
        if normalized_format in {"shp", "shapefile"}:
            output_path = out / "reproject_vector_output.shp"
            output_driver = "ESRI Shapefile"
        elif normalized_format in {"geojson", "json"}:
            output_path = out / "reproject_vector_output.geojson"
            output_driver = "GeoJSON"
        else:
            return ServiceResult.failed(
                message=f"不支持的输出格式: {output_format}，仅支持 geojson/shapefile"
            )
        meta_path = out / "reproject_vector_metadata.json"

        gdf = gpd.read_file(src_path)
        if gdf.crs is None:
            gdf = gdf.set_crs("EPSG:4326")
        wgs84_bounds = gdf.to_crs("EPSG:4326").total_bounds
        center_lon = float((wgs84_bounds[0] + wgs84_bounds[2]) / 2.0)
        center_lat = float((wgs84_bounds[1] + wgs84_bounds[3]) / 2.0)
        resolved_target_crs = resolve_target_crs(
            target_crs,
            center_lon=center_lon,
            center_lat=center_lat,
        )
        reprojected = gdf.to_crs(resolved_target_crs)
        if not keep_properties:
            reprojected = reprojected[["geometry"]]
        reprojected.to_file(output_path, driver=output_driver)
        sidecar_files = []
        if output_path.suffix.lower() == ".shp":
            sidecar_files = [
                str(path)
                for path in sorted(output_path.parent.glob(f"{output_path.stem}.*"))
                if path.is_file()
            ]

        meta = {
            "processed_at": datetime.now().isoformat(timespec="seconds"),
            "input": str(src_path),
            "output": str(output_path),
            "output_format": "shapefile" if output_path.suffix.lower() == ".shp" else "geojson",
            "sidecar_files": sidecar_files,
            "source_crs": str(gdf.crs),
            "target_crs": resolved_target_crs,
            "output_bounds": [float(value) for value in reprojected.total_bounds],
            "feature_count": int(len(reprojected)),
            "file_size_bytes": output_path.stat().st_size,
        }
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

        return ServiceResult.succeeded(
            message=f"矢量重投影完成: {len(reprojected)} 个要素 → {resolved_target_crs}",
            data={"output": str(output_path), "metadata": str(meta_path),
                  "feature_count": int(len(reprojected)), "target_crs": resolved_target_crs,
                  "source_crs": str(gdf.crs), "file_size": output_path.stat().st_size},
        )
    except ImportError as e:
        return ServiceResult.failed(message=f"缺少依赖库: {e}，请执行 pip install geopandas")
    except Exception as e:
        return ServiceResult.failed(message=f"矢量重投影失败: {e}")


def validate_palmpy_spatial_inputs(
    config_path: str,
    input_paths: dict[str, str],
    expected_grid: dict | None = None,
) -> dict:
    """Validate PALMPY GIS files against the active projected domain."""
    import configparser

    from pyproj import CRS

    errors: list[str] = []
    warnings: list[str] = []
    inspected: dict[str, dict] = {}
    parser = configparser.ConfigParser()
    parser.read(config_path, encoding="utf-8")
    if not parser.has_section("paths") or not parser.has_section("domain_0"):
        return {
            "passed": False,
            "errors": ["palmpy.ini 缺少 [paths] 或 [domain_0]"],
            "warnings": [],
            "inputs": {},
        }

    try:
        epsg = parser.getint("paths", "input_crs_epsg")
        target_crs = CRS.from_epsg(epsg)
    except Exception as exc:
        return {
            "passed": False,
            "errors": [f"input_crs_epsg 无效: {exc}"],
            "warnings": [],
            "inputs": {},
        }

    axis_units = {str(axis.unit_name or "").lower() for axis in target_crs.axis_info}
    if not target_crs.is_projected or not any("metre" in unit or "meter" in unit for unit in axis_units):
        errors.append(
            f"PALMPY 输入 CRS 必须是米制投影坐标系，当前为 {target_crs.to_string()}"
        )

    try:
        xmin = parser.getfloat("domain_0", "xmin")
        ymin = parser.getfloat("domain_0", "ymin")
        xlen = parser.getfloat("domain_0", "xlen")
        ylen = parser.getfloat("domain_0", "ylen")
        xres = parser.getfloat("domain_0", "xres")
        yres = parser.getfloat("domain_0", "yres")
    except Exception as exc:
        errors.append(f"PALMPY domain_0 网格参数无效: {exc}")
        xmin = ymin = xlen = ylen = xres = yres = 0.0

    if min(xlen, ylen, xres, yres) <= 0:
        errors.append("PALMPY xlen、ylen、xres、yres 必须大于 0")
    domain_bounds = (xmin, ymin, xmin + xlen, ymin + ylen)

    if expected_grid:
        try:
            expected_width = int(expected_grid["nx"]) + 1
            expected_height = int(expected_grid["ny"]) + 1
            expected_xlen = expected_width * float(expected_grid["dx"])
            expected_ylen = expected_height * float(expected_grid["dy"])
            if abs(xlen - expected_xlen) > max(0.01, xres * 0.01):
                errors.append(
                    f"xlen={xlen} 与 (nx+1)*dx={expected_xlen} 不一致"
                )
            if abs(ylen - expected_ylen) > max(0.01, yres * 0.01):
                errors.append(
                    f"ylen={ylen} 与 (ny+1)*dy={expected_ylen} 不一致"
                )
        except (KeyError, TypeError, ValueError) as exc:
            errors.append(f"expected_grid 无效: {exc}")
            expected_width = expected_height = 0
    else:
        expected_width = expected_height = 0

    enabled_inputs = {
        "terrain": parser.getboolean("domain_0", "doterrain", fallback=False),
        "landuse": parser.getboolean("domain_0", "dolandcover", fallback=False),
        "buildings": (
            parser.getboolean("domain_0", "dobuildings_2d", fallback=False)
            or parser.getboolean("domain_0", "dobuildings_3d", fallback=False)
        ),
    }

    for input_name, enabled in enabled_inputs.items():
        if not enabled:
            continue
        raw_path = str(input_paths.get(input_name) or "").strip()
        if not raw_path:
            errors.append(f"启用 {input_name} 时必须提供对应的本地空间数据路径")
            continue
        path = Path(raw_path)
        if not path.is_file() or path.stat().st_size == 0:
            errors.append(f"{input_name} 文件不存在或为空: {path}")
            continue

        if input_name in {"terrain", "landuse"}:
            try:
                import rasterio

                with rasterio.open(path) as dataset:
                    source_crs = CRS.from_user_input(dataset.crs) if dataset.crs else None
                    bounds = tuple(float(value) for value in dataset.bounds)
                    resolution = (abs(float(dataset.res[0])), abs(float(dataset.res[1])))
                    inspected[input_name] = {
                        "path": str(path),
                        "crs": source_crs.to_string() if source_crs else None,
                        "bounds": bounds,
                        "resolution": resolution,
                        "width": dataset.width,
                        "height": dataset.height,
                    }
                    if source_crs != target_crs:
                        errors.append(
                            f"{input_name} CRS={source_crs}，与 PALMPY "
                            f"CRS={target_crs.to_string()} 不一致"
                        )
                    tolerance_x = max(resolution[0], xres)
                    tolerance_y = max(resolution[1], yres)
                    if (
                        bounds[0] > domain_bounds[0] + tolerance_x
                        or bounds[1] > domain_bounds[1] + tolerance_y
                        or bounds[2] < domain_bounds[2] - tolerance_x
                        or bounds[3] < domain_bounds[3] - tolerance_y
                    ):
                        errors.append(
                            f"{input_name} 范围不能完整覆盖 PALMPY domain_0"
                        )
                    if resolution[0] > xres or resolution[1] > yres:
                        warnings.append(
                            f"{input_name} 原始分辨率 {resolution} 粗于 PALM 网格 "
                            f"({xres}, {yres})，不会增加真实空间细节"
                        )
                    if expected_width and expected_height and (
                        dataset.width != expected_width
                        or dataset.height != expected_height
                    ):
                        errors.append(
                            f"{input_name} 栅格尺寸为 {dataset.width}×{dataset.height}，"
                            f"但 PALM static driver 目标尺寸应为 "
                            f"{expected_width}×{expected_height} = nx+1 × ny+1"
                        )
            except Exception as exc:
                errors.append(f"读取 {input_name} 栅格失败: {exc}")
        else:
            try:
                import geopandas as gpd

                if path.suffix.lower() != ".shp":
                    errors.append(
                        "PALMPY buildings 输入必须是 shapefile 主文件 .shp，"
                        f"当前为 {path.name}"
                    )
                    continue
                missing_sidecars = [
                    str(path.with_suffix(suffix))
                    for suffix in (".dbf", ".shx", ".prj")
                    if not path.with_suffix(suffix).is_file()
                ]
                if missing_sidecars:
                    errors.append(
                        "PALMPY buildings shapefile 缺少配套文件: "
                        + ", ".join(missing_sidecars)
                    )
                    continue
                frame = gpd.read_file(path)
                source_crs = CRS.from_user_input(frame.crs) if frame.crs else None
                bounds = tuple(float(value) for value in frame.total_bounds)
                inspected[input_name] = {
                    "path": str(path),
                    "crs": source_crs.to_string() if source_crs else None,
                    "bounds": bounds,
                    "feature_count": int(len(frame)),
                }
                if source_crs != target_crs:
                    errors.append(
                        f"{input_name} CRS={source_crs}，与 PALMPY "
                        f"CRS={target_crs.to_string()} 不一致"
                    )
                if len(frame) == 0:
                    warnings.append("建筑物数据为空，PALM 域内将不包含建筑")
                elif (
                    bounds[2] < domain_bounds[0]
                    or bounds[0] > domain_bounds[2]
                    or bounds[3] < domain_bounds[1]
                    or bounds[1] > domain_bounds[3]
                ):
                    errors.append("建筑物数据与 PALMPY domain_0 没有空间交集")
            except Exception as exc:
                errors.append(f"读取 buildings 矢量失败: {exc}")

    return {
        "passed": not errors,
        "target_crs": target_crs.to_string(),
        "domain_bounds": domain_bounds,
        "errors": errors,
        "warnings": warnings,
        "inputs": inspected,
    }


# ── 6. 上传 PALM 数据到远程 ───────────────────────────────────────────


def _ssh_connect():
    """建立 SSH 连接（复用与 palm_tools 相同的模式）。"""
    from app.services.ssh_skill_client import get_shared_client
    cfg = _read_config()
    exe = get_shared_client()

    wrf_home = cfg.get("wrf", {}).get("home", "/home/user/Build_WRF")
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
        # 归档放在项目 Artifact 目录旁，避免使用系统临时目录。
        tar_path = local_path.parent / f".wpagent_upload_{uuid4().hex[:8]}.tar.gz"
        tar_path_str = str(tar_path)

        try:
            with tarfile.open(tar_path_str, "w:gz") as tar:
                tar.add(local_path, arcname=".")
        except Exception as e:
            Path(tar_path_str).unlink(missing_ok=True)
            return ServiceResult.failed(message=f"打包失败: {e}")

        tar_size = tar_path.stat().st_size

        # ConfigVersion 使用独立远程目录；上传前清空，杜绝残留文件冒充本次输入。
        clean_ec, clean_out, clean_err = exe.execute(
            f"rm -rf {shlex.quote(remote_dir)} && "
            f"mkdir -p {shlex.quote(remote_dir)}"
        )
        if clean_ec != 0:
            tar_path.unlink(missing_ok=True)
            return ServiceResult.failed(
                message=f"远程输入目录准备失败: {clean_err or clean_out}"
            )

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

            uploaded = exe.upload_file(
                str(tar_path),
                remote_tar,
                progress_callback=_up_progress,
            )
            if not uploaded:
                raise RuntimeError("SSH upload_file 返回失败")
            emit("upload_progress", {"transferred": tar_size, "total": tar_size, "percent": 100})
        except Exception as e:
            tar_path.unlink(missing_ok=True)
            return ServiceResult.failed(message=f"上传失败: {e}")

        # 远程解包
        ec, out, err = exe.execute(
            f"tar xzf {shlex.quote(remote_tar)} "
            f"-C {shlex.quote(remote_dir)} && "
            f"rm -f {shlex.quote(remote_tar)} && echo OK"
        )
        tar_path.unlink(missing_ok=True)

        if "OK" not in out:
            return ServiceResult.failed(
                message=f"远程解包失败: {err[:500] if err else out[:500]}"
            )

        # 逐项核对相对路径和文件大小，不能只看共享目录中的总文件数。
        _, remote_count_str, _ = exe.execute(
            f"find {shlex.quote(remote_dir)} -type f 2>/dev/null | wc -l"
        )
        remote_count = int(remote_count_str.strip()) if remote_count_str.strip().isdigit() else 0
        expected_manifest = {
            str(path.relative_to(local_path)).replace("\\", "/"): path.stat().st_size
            for path in all_files
        }
        missing_remote: list[str] = []
        size_mismatch: list[dict] = []
        for relative_path, local_size in expected_manifest.items():
            remote_path = f"{remote_dir.rstrip('/')}/{relative_path}"
            _, size_out, _ = exe.execute(
                f"test -f {shlex.quote(remote_path)} && "
                f"stat -c %s {shlex.quote(remote_path)} || echo MISSING"
            )
            remote_size_text = size_out.strip()
            if remote_size_text == "MISSING" or not remote_size_text.isdigit():
                missing_remote.append(relative_path)
            elif int(remote_size_text) != local_size:
                size_mismatch.append({
                    "path": relative_path,
                    "local_size": local_size,
                    "remote_size": int(remote_size_text),
                })
        if (
            remote_count != len(expected_manifest)
            or missing_remote
            or size_mismatch
        ):
            return ServiceResult.failed(
                message="PALM 输入上传后的远程清单验收失败",
                data={
                    "expected_file_count": len(expected_manifest),
                    "remote_file_count": remote_count,
                    "missing_remote": missing_remote,
                    "size_mismatch": size_mismatch,
                },
            )

        return ServiceResult.succeeded(
            message=f"上传完成: {len(all_files)} 个文件 ({total_size / 1024 / 1024:.1f}MB) → {remote_dir}",
            data={
                "local_dir": str(local_path),
                "remote_dir": remote_dir,
                "files_uploaded": len(all_files),
                "total_size_bytes": total_size,
                "remote_file_count": remote_count,
                "files": [str(f.relative_to(local_path)) for f in all_files[:50]],
                "verified_manifest": expected_manifest,
            },
        )
    except Exception as e:
        return ServiceResult.failed(message=f"上传失败: {e}")
