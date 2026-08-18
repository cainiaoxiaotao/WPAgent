"""为成都雷达站点生成 10km×10km 建筑数据（复现 sichuan_B_10km_32648 的加工方式）。

源数据: data/gis/sichuan_building/sichuan.shp (EPSG:4326, 字段 Height)
处理:   以站点为中心 UTM(EPSG:32648) 取 ±5000m 方形 bbox 裁剪, 重投影 32648,
        字段映射 Height→HEIGHT_TOP, 补 HEIGHT_BOT=0 / ID=序号 / BLDGTYP=3
输出:   data/gis/sichuan_building_utm/sichuan_{letter}_10km_32648.shp
"""

from pathlib import Path

import geopandas as gpd
from pyproj import Transformer
from shapely.geometry import box

OUT_DIR = Path("data/gis/sichuan_building_utm")
SRC = "data/gis/sichuan_building/sichuan.shp"
HALF = 5000.0

STATIONS = {
    "A": (30.540155, 104.314474),
    "C": (30.564304, 104.270814),
    "D": (30.645906, 104.248339),
    "E": (30.507612, 104.202937),
    "F": (30.429586, 104.113312),
    "G": (30.390430, 104.084147),
    "H": (30.489924, 104.067955),
    "I": (30.607659, 104.307373),
}

t_utm = Transformer.from_crs("EPSG:4326", "EPSG:32648", always_xy=True)
t_4326 = Transformer.from_crs("EPSG:32648", "EPSG:4326", always_xy=True)


def utm_box(lat: float, lon: float) -> box:
    cx, cy = t_utm.transform(lon, lat)
    return box(cx - HALF, cy - HALF, cx + HALF, cy + HALF)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for letter, (lat, lon) in STATIONS.items():
        out_path = OUT_DIR / f"sichuan_{letter}_10km_32648.shp"
        rough = (lon - 0.08, lat - 0.08, lon + 0.08, lat + 0.08)
        crop = gpd.read_file(SRC, bbox=rough)
        mask = gpd.GeoDataFrame(
            geometry=[utm_box(lat, lon)], crs="EPSG:32648"
        ).to_crs("EPSG:4326").geometry.iloc[0]
        clipped = gpd.clip(crop, mask)
        if clipped.empty:
            print(f"[{letter}] 无建筑要素, 跳过")
            continue
        out = clipped.to_crs("EPSG:32648").copy()
        out["HEIGHT_TOP"] = out["Height"].astype(float)
        out["HEIGHT_BOT"] = 0.0
        out["ID"] = range(1, len(out) + 1)
        out["BLDGTYP"] = 3
        out = out[["HEIGHT_TOP", "HEIGHT_BOT", "ID", "BLDGTYP", "geometry"]]
        out.to_file(out_path)
        b = out.total_bounds
        clon, clat = t_4326.transform((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
        print(
            f"[{letter}] {out_path.name} count={len(out)} "
            f"w={b[2] - b[0]:.0f}m h={b[3] - b[1]:.0f}m "
            f"center=({clat:.6f}, {clon:.6f})"
        )


if __name__ == "__main__":
    main()
