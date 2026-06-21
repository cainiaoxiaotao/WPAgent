"""OSM Building Footprints Handler。

包装 provider_palm_prep.download_building_osm 为 DataSourceHandler 接口。
"""

from __future__ import annotations

from app.data_sources.interface import DataSourceHandler, FetchResult


class OSMHandler(DataSourceHandler):
    """从 Overpass API 下载 OSM 建筑足迹。"""

    def fetch(self, source_config: dict, params: dict, target_dir: str) -> FetchResult:
        from app.functions.provider_palm_prep import download_building_osm

        bbox = params.get("bbox", "")
        if not bbox:
            return FetchResult.failed(message="缺少必填参数 bbox")

        result = download_building_osm(bbox=bbox, output_dir=target_dir)
        if result.status == "succeeded":
            data = result.data or {}
            return FetchResult.succeeded(
                message=result.message,
                files=[str(data.get("output", ""))],
                data=data,
            )
        return FetchResult.failed(message=result.message, errors=[result.message])
