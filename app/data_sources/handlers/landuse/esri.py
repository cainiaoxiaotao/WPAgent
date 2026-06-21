"""ESRI Land Use / Land Cover Handler。

包装 provider_palm_prep.download_landuse_esri 为 DataSourceHandler 接口。
"""

from __future__ import annotations

from app.data_sources.interface import DataSourceHandler, FetchResult


class ESRIHandler(DataSourceHandler):
    """从 ESRI ArcGIS ImageServer 下载 Sentinel-2 土地覆盖数据。"""

    def fetch(self, source_config: dict, params: dict, target_dir: str) -> FetchResult:
        from app.functions.provider_palm_prep import download_landuse_esri

        bbox = params.get("bbox", "")
        if not bbox:
            return FetchResult.failed(message="缺少必填参数 bbox")

        year = params.get("year", 2024)
        try:
            year = int(year)
        except (ValueError, TypeError):
            year = 2024

        result = download_landuse_esri(bbox=bbox, output_dir=target_dir, year=year)
        if result.status == "succeeded":
            data = result.data or {}
            return FetchResult.succeeded(
                message=result.message,
                files=[str(data.get("output", ""))],
                data=data,
            )
        return FetchResult.failed(message=result.message, errors=[result.message])
