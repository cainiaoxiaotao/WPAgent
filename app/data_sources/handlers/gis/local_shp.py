"""本地 GIS 文件 Handler。

支持 SHP / GeoJSON / GPKG 格式的用户自定义数据源。
对 SHP 文件自动复制配套文件（.shx, .dbf, .prj 等），
同时可选输出 GeoJSON 副本以便 PALMPY 直接使用。
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from app.data_sources.interface import DataSourceHandler, FetchResult


class LocalShpHandler(DataSourceHandler):
    """从本地路径导入 GIS 文件作为数据源。"""

    def fetch(self, source_config: dict, params: dict, target_dir: str) -> FetchResult:
        file_path = params.get("file_path", "")
        if not file_path:
            return FetchResult.failed(message="缺少必填参数 file_path")

        src = Path(file_path)
        if not src.exists():
            return FetchResult.failed(message=f"文件不存在: {file_path}")

        supported = {".shp", ".geojson", ".json", ".gpkg"}
        if src.suffix.lower() not in supported:
            return FetchResult.failed(
                message=f"不支持的文件格式: {src.suffix}，仅支持 {supported}"
            )

        target_crs = params.get("target_crs", "")

        out = Path(target_dir)
        out.mkdir(parents=True, exist_ok=True)

        output_files: list[str] = []

        if src.suffix.lower() == ".shp":
            # SHP 需复制配套文件
            copied = self._copy_shp_package(src, out)
            if not copied:
                return FetchResult.failed(
                    message=f"SHP 配套文件不完整，至少需要 .shx 和 .dbf: {file_path}"
                )
            output_files.extend(copied)

            # 可选输出 GeoJSON 副本
            if target_crs:
                try:
                    geojson_path = self._shp_to_geojson(src, out, target_crs)
                    if geojson_path:
                        output_files.append(geojson_path)
                except ImportError:
                    pass  # geopandas 未安装时不强求
                except Exception:
                    pass  # 转换失败不阻塞整体流程
        else:
            # GeoJSON / GPKG 直接复制
            dst = out / src.name
            shutil.copy2(src, dst)
            output_files.append(str(dst))

            # 可选重投影
            if target_crs and target_crs != "EPSG:4326":
                try:
                    reprojected = self._reproject_file(str(dst), target_crs)
                    if reprojected:
                        output_files.append(reprojected)
                except ImportError:
                    pass
                except Exception:
                    pass

        # 写入元数据
        meta = {
            "source": source_config.get("id", "custom_gis"),
            "input_file": file_path,
            "input_format": src.suffix.lower(),
            "file_size_bytes": src.stat().st_size,
            "target_crs": target_crs or "EPSG:4326",
            "output_dir": str(out),
            "files": output_files,
        }
        meta_path = out / "custom_gis_metadata.json"
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        output_files.append(str(meta_path))

        return FetchResult.succeeded(
            message=f"本地 GIS 文件已导入: {src.name} → {len(output_files)} 个输出文件",
            files=output_files,
            data=meta,
        )

    # ── 内部辅助 ──────────────────────────────────────────────────

    @staticmethod
    def _copy_shp_package(src: Path, dst_dir: Path) -> list[str]:
        """复制 SHP 及其配套文件。"""
        stem = src.stem
        parent = src.parent
        copied: list[str] = []

        # SHP 最少需要 .shp + .shx + .dbf
        required = {".shp", ".shx", ".dbf"}
        found = set()

        for f in parent.iterdir():
            if f.stem == stem and f.suffix.lower() in required | {".prj", ".sbn", ".sbx", ".cpg", ".xml"}:
                target = dst_dir / f.name
                shutil.copy2(f, target)
                copied.append(str(target))
                found.add(f.suffix.lower())

        if not required.issubset(found):
            return []
        return copied

    @staticmethod
    def _shp_to_geojson(src: Path, dst_dir: Path, target_crs: str) -> str | None:
        """将 SHP 转为 GeoJSON（可选）。"""
        import geopandas as gpd

        gdf = gpd.read_file(src)
        if gdf.crs is None:
            gdf = gdf.set_crs("EPSG:4326")
        if target_crs and target_crs != str(gdf.crs):
            gdf = gdf.to_crs(target_crs)

        geojson_path = dst_dir / f"{src.stem}.geojson"
        gdf.to_file(geojson_path, driver="GeoJSON")
        return str(geojson_path)

    @staticmethod
    def _reproject_file(file_path: str, target_crs: str) -> str | None:
        """重投影 GeoJSON/GPKG 文件。"""
        import geopandas as gpd

        p = Path(file_path)
        gdf = gpd.read_file(file_path)
        gdf = gdf.to_crs(target_crs)
        out_path = p.parent / f"{p.stem}_{target_crs.replace(':', '_')}{p.suffix}"
        gdf.to_file(out_path, driver="GeoJSON" if p.suffix.lower() in (".geojson", ".json") else None)
        return str(out_path)
