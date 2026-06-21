"""SRTM DEM Handler。

包装 provider_palm_prep.download_dem_srtm 为 DataSourceHandler 接口。
"""

from __future__ import annotations

from app.data_sources.interface import DataSourceHandler, FetchResult


class SRTMHandler(DataSourceHandler):
    """从 AWS Terrain Tiles 下载 SRTM DEM。"""

    def fetch(self, source_config: dict, params: dict, target_dir: str) -> FetchResult:
        from app.functions.provider_palm_prep import download_dem_srtm

        bbox = params.get("bbox", "")
        if not bbox:
            return FetchResult.failed(message="缺少必填参数 bbox")

        resolution = params.get("resolution", "30m")

        result = download_dem_srtm(bbox=bbox, output_dir=target_dir, resolution=resolution)
        if result.status == "succeeded":
            data = result.data or {}
            return FetchResult.succeeded(
                message=result.message,
                files=[str(data.get("output", ""))],
                data=data,
            )
        return FetchResult.failed(message=result.message, errors=[result.message])
